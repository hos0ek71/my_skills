"""Run-local SQLite review ledger. The caller provides sealed posting evidence."""
from collections import Counter
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import time
import uuid

from judgment_schema import judgment_errors

BATCH_ROWS = 8
BATCH_BYTES = 24_000
PAGE_BYTES = 16_000
LEASE_SECONDS = 420
MAX_FAILURES = 3
MAX_ASSIGNMENTS = 8


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def error(row_id, field, code, message, retryable=True):
    return {"row_id": row_id, "field": field, "code": code, "message": message, "retryable": retryable}


def evidence_page(packet, offset=0):
    body = packet["body"]
    lo, hi = offset, min(len(body), offset + PAGE_BYTES)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(encode(body[offset:mid]).encode()) <= PAGE_BYTES:
            lo = mid
        else:
            hi = mid - 1
    return {"body": body[offset:lo], "offset": offset, "next_offset": lo if lo < len(body) else None}, lo


class ReviewQueue:
    def __init__(self, path, *, clock=time.time):
        self.path, self.clock = Path(path), clock

    @contextmanager
    def db(self, write=False, create=False):
        if create:
            try:
                os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
            except FileExistsError:
                pass
        info = self.path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Invalid evaluation database")
        # Open existing ledgers without implicit creation.
        uri = self.path.resolve().as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if create and version == 0:
                db.execute("PRAGMA journal_mode=WAL")
                db.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS review(id INTEGER PRIMARY KEY CHECK(id=1), revision TEXT NOT NULL,
                        seal TEXT NOT NULL, changed REAL NOT NULL, last_saved REAL, final_attempts INTEGER DEFAULT 0,
                        allow_retry INTEGER NOT NULL DEFAULT 0, validation_errors INTEGER NOT NULL DEFAULT 0);
                    CREATE TABLE IF NOT EXISTS rows(row_id INTEGER PRIMARY KEY, posting_id TEXT NOT NULL, status TEXT NOT NULL,
                        packet_hash TEXT NOT NULL, failures INTEGER NOT NULL DEFAULT 0, assignments INTEGER NOT NULL DEFAULT 0,
                        last_error TEXT, judgment TEXT, judgment_hash TEXT, saved REAL, accepted_batch TEXT);
                    CREATE TABLE IF NOT EXISTS leases(batch_id TEXT PRIMARY KEY, token TEXT NOT NULL, expires REAL NOT NULL,
                        closed INTEGER NOT NULL DEFAULT 0);
                    CREATE TABLE IF NOT EXISTS items(batch_id TEXT REFERENCES leases(batch_id), row_id INTEGER REFERENCES rows(row_id),
                        delivered INTEGER NOT NULL, PRIMARY KEY(batch_id,row_id));
                    PRAGMA user_version=1;
                    COMMIT;
                """)
            elif version != 1:
                raise ValueError("Unknown evaluation database version")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db

    @staticmethod
    def meta(db, revision=None, seal=None):
        row = db.execute("SELECT * FROM review WHERE id=1").fetchone()
        if row is None:
            raise ValueError("Review is not initialized")
        if revision is not None and revision != row["revision"]:
            raise ValueError("NOTION_REVISION_MISMATCH")
        if seal is not None and seal != row["seal"]:
            raise ValueError("REVIEW_EVIDENCE_CHANGED")
        return row

    def initialize(self, revision, seal, packets, draft):
        now = self.clock()
        with self.db(write=True, create=True) as db:
            if db.execute("SELECT 1 FROM review").fetchone():
                self.meta(db, revision, seal)
                return
            db.execute("INSERT INTO review(id,revision,seal,changed) VALUES(1,?,?,?)", (revision, seal, now))
            db.executemany("INSERT INTO rows(row_id,posting_id,status,packet_hash) VALUES(?,?,?,?)",
                           ((i, row["posting_id"], row["status"], fingerprint(row)) for i, row in packets.items()))
            for item in draft:
                self.store(db, item, now, None)
            if draft:
                db.execute("UPDATE review SET last_saved=?", (now,))

    @staticmethod
    def store(db, item, now, batch):
        value = encode(item)
        db.execute("""UPDATE rows SET judgment=?,judgment_hash=?,saved=?,accepted_batch=?,last_error=NULL
                      WHERE row_id=? AND judgment IS NULL""",
                   (value, token_hash(value), now, batch, item["row_id"]))

    def binding(self, revision, seal):
        with self.db() as db:
            self.meta(db, revision, seal)

    @staticmethod
    def packet(row, packets):
        packet = packets[row["row_id"]]
        if fingerprint(packet) != row["packet_hash"]:
            raise ValueError("REVIEW_EVIDENCE_CHANGED")
        return packet

    def lease(self, packets, revision):
        now = self.clock()
        with self.db(write=True) as db:
            self.meta(db, revision)
            if db.execute("SELECT 1 FROM leases WHERE closed=0 AND expires>?", (now,)).fetchone():
                return {"batch_id": None, "reason": "lease_in_use"}
            rows = db.execute("""SELECT * FROM rows WHERE judgment IS NULL AND failures<? AND assignments<?
                               ORDER BY (last_error IS NULL),row_id LIMIT ?""",
                              (MAX_FAILURES, MAX_ASSIGNMENTS, BATCH_ROWS)).fetchall()
            selected = []
            used = 0
            for row in rows:
                packet = self.packet(row, packets)
                size = len(encode(packet).encode())
                if selected and used + size > BATCH_BYTES:
                    break
                if size > BATCH_BYTES:
                    page, delivered = evidence_page(packet)
                    packet = {**packet, **page}
                else:
                    delivered = len(packet["body"])
                selected.append((row["row_id"], delivered, packet))
                used += size
            if not selected:
                return {"batch_id": None, "reason": "no_assignable_rows"}
            batch, token, expiry = uuid.uuid4().hex, secrets.token_hex(24), now + LEASE_SECONDS
            db.execute("INSERT INTO leases(batch_id,token,expires) VALUES(?,?,?)", (batch, token_hash(token), expiry))
            db.executemany("INSERT INTO items VALUES(?,?,?)", ((batch, i, seen) for i, seen, _ in selected))
            db.executemany("UPDATE rows SET assignments=assignments+1 WHERE row_id=?", ((i,) for i, _, _ in selected))
            db.execute("UPDATE review SET changed=?", (now,))
            return {"batch_id": batch, "lease_id": token, "expires_at": expiry, "criteria_revision": revision,
                    "postings": [p for _, _, p in selected]}

    @staticmethod
    def get_lease(db, batch, token):
        return db.execute("SELECT * FROM leases WHERE batch_id=? AND token=?", (batch, token_hash(token))).fetchone()

    def page(self, packets, revision, batch, token, row_id, offset):
        with self.db(write=True) as db:
            self.meta(db, revision)
            lease = self.get_lease(db, batch, token)
            row = db.execute("""SELECT rows.*,items.delivered FROM rows JOIN items USING(row_id)
                              WHERE items.batch_id=? AND row_id=?""", (batch, row_id)).fetchone()
            if not lease or lease["closed"] or lease["expires"] <= self.clock() or not row:
                raise ValueError("LEASE_EXPIRED_OR_INVALID")
            packet = self.packet(row, packets)
            if not 0 <= offset <= row["delivered"] or offset >= len(packet["body"]):
                raise ValueError("INVALID_EVIDENCE_OFFSET")
            page, delivered = evidence_page(packet, offset)
            db.execute("UPDATE items SET delivered=max(delivered,?) WHERE batch_id=? AND row_id=?",
                       (delivered, batch, row_id))
            return {"row_id": row_id, **page}

    def submit(self, revision, batch, token, judgments, check):
        now = self.clock()
        saved, repeated, errors = [], [], []
        ids = Counter(item["row_id"] for item in judgments
                      if isinstance(item, dict) and type(item.get("row_id")) is int)
        with self.db(write=True) as db:
            self.meta(db, revision)
            lease = self.get_lease(db, batch, token)
            rows = {r["row_id"]: r for r in db.execute("""SELECT rows.*,items.delivered FROM rows JOIN items USING(row_id)
                                                      WHERE items.batch_id=?""", (batch,))} if lease else {}
            for item in judgments:
                i = item.get("row_id") if isinstance(item, dict) else None
                row = rows.get(i) if type(i) is int else None
                if not lease or not row:
                    errors.append(error(i if type(i) is int else None, "row_id", "NOT_IN_BATCH", "Use a row assigned to this lease."))
                    continue
                if ids[i] > 1:
                    if not any(e["row_id"] == i and e["code"] == "DUPLICATE_ROW" for e in errors):
                        errors.append(error(i, "row_id", "DUPLICATE_ROW", "Submit one decision per row."))
                    continue
                if row["judgment"] is not None:
                    if row["accepted_batch"] == batch and not judgment_errors(item) and row["judgment"] == encode(item):
                        repeated.append(i)
                    else:
                        errors.append(error(i, "row_id", "JUDGMENT_CONFLICT", "An accepted decision exists for this row.", False))
                    continue
                if lease["expires"] <= now or lease["closed"]:
                    errors.append(error(i, "lease_id", "LEASE_EXPIRED", "Request the next available batch."))
                    continue
                invalid = judgment_errors(item) or check(item, row["delivered"])
                if invalid:
                    count_failure = all(e["code"] != "EVIDENCE_NOT_READ" for e in invalid)
                    db.execute("UPDATE rows SET failures=failures+?,last_error=? WHERE row_id=?",
                               (int(count_failure), invalid[0]["code"], i))
                    db.execute("UPDATE review SET validation_errors=validation_errors+?", (int(count_failure),))
                    errors.extend({**e, "row_id": i,
                                   "retryable": row["failures"] + count_failure < MAX_FAILURES and e.get("retryable", True)}
                                  for e in invalid)
                    continue
                self.store(db, item, now, batch)
                saved.append(i)
            # An incomplete or mixed submission releases the remainder for another lease.
            # Evidence paging errors keep the lease so the already delivered cursor can be used.
            if lease and not any(e["code"] == "EVIDENCE_NOT_READ" for e in errors):
                db.execute("UPDATE leases SET closed=1 WHERE batch_id=?", (batch,))
            if saved:
                db.execute("UPDATE review SET changed=?,last_saved=?", (now, now))
        return {"saved_row_ids": saved, "already_saved_row_ids": repeated, "errors": errors,
                "retry_row_ids": sorted({e["row_id"] for e in errors if e["retryable"] and e["row_id"] in rows})}

    def completed(self, revision):
        with self.db() as db:
            self.meta(db, revision)
            decisions = db.execute("SELECT row_id,judgment,judgment_hash FROM rows ORDER BY row_id").fetchall()
            if any(r["judgment"] is None for r in decisions):
                return None
            result = []
            for row in decisions:
                item = json.loads(row["judgment"])
                if token_hash(row["judgment"]) != row["judgment_hash"] or item["row_id"] != row["row_id"]:
                    raise ValueError("JUDGMENT_INTEGRITY")
                result.append(item)
            return result

    def progress(self):
        now = self.clock()
        with self.db() as db:
            meta = self.meta(db)
            lease = db.execute("SELECT * FROM leases WHERE closed=0 AND expires>?", (now,)).fetchone()
            rows = db.execute("SELECT * FROM rows").fetchall()
            leased = ({r[0] for r in db.execute("SELECT row_id FROM items WHERE batch_id=?", (lease["batch_id"],))}
                      if lease else set())
            counts = Counter()
            images = Counter()
            for row in rows:
                if row["judgment"]:
                    value = json.loads(row["judgment"])
                    unavailable = row["status"] not in {"ok", "mixed"} and not value.get("image_reviewed")
                    counts["unavailable_reviewed" if unavailable else "validated"] += 1
                    images["reviewed"] += int(row["status"] == "image" and value.get("image_reviewed") is True)
                elif row["row_id"] in leased:
                    counts["leased"] += 1
                elif row["failures"] >= MAX_FAILURES or row["assignments"] >= MAX_ASSIGNMENTS:
                    counts["paused"] += 1
                else:
                    counts["retry_required" if row["last_error"] else "pending"] += 1
                images["total"] += int(row["status"] == "image")
            saved = counts["validated"] + counts["unavailable_reviewed"]
            state = ("review_completed" if saved == len(rows) else "reviewing" if lease else "review_retry_pending"
                     if counts["retry_required"] else "review_waiting_client" if counts["pending"] else "review_paused")
            return {"state": state, "criteria_revision": meta["revision"], "total": len(rows), "saved": saved,
                    "remaining": len(rows)-saved, "counts": dict(counts), "image": dict(images),
                    "current_batch": lease["batch_id"] if lease else None, "lease_expires_at": lease["expires"] if lease else None,
                    "last_saved_at": meta["last_saved"], "last_activity_at": meta["changed"],
                    "validation_failures": meta["validation_errors"],
                    "retried_assignments": sum(max(r["assignments"]-1, 0) for r in rows),
                    "finalization_attempts": meta["final_attempts"], "retry_available": not meta["allow_retry"],
                    "stalled": saved < len(rows) and not lease and now - meta["changed"] >= LEASE_SECONDS}

    def allow_retry(self):
        with self.db(write=True) as db:
            meta = self.meta(db)
            if meta["allow_retry"]:
                raise ValueError("REVIEW_RETRY_BUDGET_EXHAUSTED")
            db.execute("UPDATE review SET allow_retry=1,changed=?", (self.clock(),))
            db.execute("""UPDATE rows SET failures=0,assignments=0
                          WHERE judgment IS NULL AND (failures>=? OR assignments>=?)""", (MAX_FAILURES, MAX_ASSIGNMENTS))

    def reserve_finalization(self, maximum=3):
        with self.db(write=True) as db:
            self.meta(db)
            return bool(db.execute("UPDATE review SET final_attempts=final_attempts+1 WHERE final_attempts<?", (maximum,)).rowcount)
