"""OpenAI's Streamable HTTP MCP Events webhook profile."""
from collections import deque
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import stat
from pathlib import Path
import secrets
import socket
import sqlite3
import threading
import time
from urllib.parse import urlsplit

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rank-companies/scripts'))

from stage_inputs import BATCH_ID, private_dir, write_private

DESCRIPTIONS = {
    "pipeline.started": "The reserved job-search run started.",
    "pipeline.review_ready": "Verified posting batches for this run are ready for review.",
    "pipeline.completed": "Verified result files for this run are available. The result may be partial.",
    "pipeline.failed": "This run stopped with a pipeline error.",
    "review.continuation_ready": "A leased evaluation has unresolved rows and is ready for an approved follow-up.",
}
RUN_ID = {"type": "string", "pattern": "^[0-9a-f]{32}$"}
PAYLOAD_TYPES = {
    "run_id": RUN_ID,
    "status": {"enum": ["running", "awaiting_judgments", "complete", "partial", "failed"]},
    "phase": {"type": "string"},
    "state_version": {"type": "integer", "minimum": 1},
    "listing_rows": {"type": ["integer", "null"]},
    "processed": {"type": ["integer", "null"]},
    "review_ready": {"type": "boolean"},
    "results_ready": {"type": "boolean"},
    "recoverable": {"type": "boolean"},
    "error_code": {"type": ["string", "null"]},
}
TTL = 24 * 3600
RETENTION = 7 * TTL
MAX_ATTEMPTS = 5
MAX_SUBSCRIPTIONS = 80


class EventError(ValueError):
    def __init__(self, code, message, **data):
        super().__init__(message)
        self.code = code
        self.data = data


def iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat().replace("+00:00", "Z")


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def validate_event(event):
    if (not isinstance(event, dict)
            or event.keys() != {"eventId", "name", "timestamp", "data", "cursor"}
            or event["name"] not in DESCRIPTIONS or event["cursor"] is not None
            or not isinstance(event["eventId"], str) or not event["eventId"].startswith("evt_")):
        raise ValueError("invalid_event")
    data = event["data"]
    if (not isinstance(data, dict) or data.keys() != PAYLOAD_TYPES.keys()
            or not isinstance(data["run_id"], str) or not BATCH_ID.fullmatch(data["run_id"])
            or data["status"] not in PAYLOAD_TYPES["status"]["enum"]
            or data["phase"] not in {"build", "collect", "pack", "outputs", "pipeline", "review"}
            or data["error_code"] not in {None, "RUN_INTERRUPTED", "PIPELINE_FAILED"}
            or type(data["state_version"]) is not int or data["state_version"] < 1
            or any(type(data[k]) is not bool for k in ("review_ready", "results_ready", "recoverable"))
            or any(data[k] is not None and (type(data[k]) is not int or data[k] < 0) for k in ("listing_rows", "processed"))):
        raise ValueError("invalid_event_data")


def descriptor():
    return {"events": [
        {"name": name, "description": description, "delivery": ["webhook"],
         "inputSchema": {"type": "object", "properties": {"run_id": RUN_ID},
                         "required": ["run_id"], "additionalProperties": False},
         "payloadSchema": {"type": "object", "properties": PAYLOAD_TYPES,
                           "required": list(PAYLOAD_TYPES), "additionalProperties": False}}
        for name, description in DESCRIPTIONS.items()
    ]}


def webhook_url(url):
    from safe_http import parse_https

    if not isinstance(url, str) or len(url) > 2048 or not url.isascii() or "#" in url:
        raise ValueError("invalid_callback_url")
    parsed = parse_https(url)
    host = parsed.hostname
    if ("." not in host or host.endswith((".localhost", ".local", ".internal", "."))
            or not any(c.isalpha() for c in host)):
        raise ValueError("invalid_callback_url")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return parsed
    raise ValueError("invalid_callback_url")


def signing_key(secret):
    if not isinstance(secret, str) or not secret.startswith("whsec_") or len(secret) > 100:
        raise ValueError("invalid_secret")
    raw = base64.b64decode(secret[6:], validate=True)
    if not 24 <= len(raw) <= 64:
        raise ValueError("invalid_secret_length")
    return raw


def signature(key, event_id, timestamp, body):
    signed = f"{event_id}.{timestamp}.".encode() + body
    return "v1," + base64.b64encode(hmac.digest(key, signed, "sha256")).decode()


def post_webhook(url, body, headers):
    from safe_http import PinnedHTTPSConnection, public_address

    parsed = webhook_url(url)
    addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not public_address(a[4][0]) for a in addresses):
        raise ValueError("non_public_destination")
    connection = PinnedHTTPSConnection(parsed.hostname, addresses[:2], timeout=5)
    target = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
    try:
        connection.request("POST", target, body=body, headers=headers)
        with connection.getresponse() as response:
            return response.status, response.read(4097) if 200 <= response.status < 300 else b""
    finally:
        connection.close()


class EventStore:
    def __init__(self, root, owner, access, *, send=post_webhook, clock=time.time, hosts=()):
        directory = private_dir(Path(root) / ".events", create=True)
        self.path = directory / "events.sqlite"
        if not self.path.exists():
            try:
                write_private(self.path, b"")
            except FileExistsError:
                pass
        info = self.path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Events database must be a private owned file")
        self.owner, self.access, self.send, self.clock = owner, access, send, clock
        self.hosts = frozenset(hosts)
        self.delivery_lock = threading.RLock()
        self.wake = threading.Event()
        self.challenges = deque(maxlen=20)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS subscriptions (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, run_id TEXT NOT NULL,
                    name TEXT NOT NULL, url TEXT NOT NULL, secret BLOB NOT NULL,
                    previous BLOB, rotate_until REAL NOT NULL DEFAULT 0,
                    starts REAL NOT NULL, expires REAL NOT NULL, verified REAL NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY, created REAL NOT NULL, body BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS deliveries (
                    sub_id TEXT REFERENCES subscriptions(id) ON DELETE CASCADE,
                    event_id TEXT REFERENCES events(id) ON DELETE CASCADE,
                    attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', last_error TEXT,
                    PRIMARY KEY (sub_id, event_id)
                );
                CREATE INDEX IF NOT EXISTS delivery_due ON deliveries(status, due);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=2)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield connection

    def identity(self, params, unsubscribe=False):
        allowed = {"name", "arguments", "delivery"} if unsubscribe else {"name", "arguments", "delivery", "ttlMs", "cursor", "maxAgeMs"}
        if not isinstance(params, dict) or params.keys() - allowed - {"_meta"}:
            raise EventError(-32602, "Invalid params")
        name, arguments, delivery = (params.get(k) for k in ("name", "arguments", "delivery"))
        if not isinstance(name, str) or name not in DESCRIPTIONS:
            raise EventError(-32023, "NotFound", kind="event")
        expected = {"mode", "url"} if unsubscribe else {"mode", "url", "secret"}
        if (not isinstance(delivery, dict) or delivery.keys() != expected
                or not isinstance(arguments, dict) or arguments.keys() != {"run_id"}):
            raise EventError(-32602, "Invalid params")
        run_id = arguments["run_id"]
        if not isinstance(run_id, str) or not BATCH_ID.fullmatch(run_id):
            raise EventError(-32602, "Invalid params")
        if delivery["mode"] != "webhook":
            raise EventError(-32026, "Unsupported", feature="deliveryMode")
        url = delivery["url"]
        try:
            parsed = webhook_url(url)
        except ValueError:
            raise EventError(-32602, "Invalid callback URL") from None
        if self.hosts and parsed.hostname not in self.hosts:
            raise EventError(-32024, "Forbidden")
        sub_id = "sub_" + hashlib.sha256(encode([self.owner, url, name, arguments])).hexdigest()
        return sub_id, run_id, name, url

    def signed(self, sub_id, event_id, envelope, keys):
        body = encode(envelope)
        if len(body) > 262144:
            raise ValueError("body_limit")
        now = int(self.clock())
        headers = {"Content-Type": "application/json", "webhook-id": event_id,
                   "webhook-timestamp": str(now), "X-MCP-Subscription-Id": sub_id,
                   "webhook-signature": " ".join(signature(key, event_id, now, body) for key in keys)}
        return body, headers

    def verify_callback(self, sub_id, url, key):
        now = self.clock()
        if len(self.challenges) == self.challenges.maxlen and self.challenges[0] > now - 60:
            raise EventError(-32025, "ResourceExhausted", limit="callbackVerification")
        self.challenges.append(now)
        challenge = secrets.token_urlsafe(32)
        envelope = {"type": "verification", "challenge": challenge}
        body, headers = self.signed(sub_id, "msg_" + secrets.token_hex(16), envelope, [key])
        reason = "challenge_failed"
        try:
            status, response = self.send(url, body, headers)
            if 200 <= status < 300 and len(response) <= 4096:
                echoed = json.loads(response).get("challenge")
                if isinstance(echoed, str) and hmac.compare_digest(echoed.encode(), challenge.encode()) and self.clock() < now + 30:
                    return
        except TimeoutError:
            reason = "timeout"
        except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException):
            pass
        # Use the code documented by ChatGPT's deployment profile.
        raise EventError(-32015, "CallbackEndpointError", reason=reason)

    def subscribe(self, params):
        sub_id, run_id, name, url = self.identity(params)
        ttl = params.get("ttlMs")
        if ttl is not None and (type(ttl) is not int or ttl <= 0):
            raise EventError(-32602, "Invalid params")
        maximum_age = params.get("maxAgeMs")
        if maximum_age is not None and (type(maximum_age) is not int or maximum_age < 0):
            raise EventError(-32602, "Invalid params")
        if params.get("cursor") is not None:
            raise EventError(-32026, "Unsupported", feature="cursorReplay")
        try:
            key = signing_key(params["delivery"]["secret"])
        except ValueError:
            raise EventError(-32602, "Invalid signing secret") from None

        with self.delivery_lock:
            now = self.clock()
            self.purge(now)
            state = self.access(run_id)
            if state is None:
                raise EventError(-32024, "Forbidden")
            with self.db() as db:
                old = db.execute("SELECT * FROM subscriptions WHERE id=?", (sub_id,)).fetchone()
                live = old is not None and old["enabled"] and old["expires"] > now
                if not live:
                    count = db.execute("SELECT count(*) FROM subscriptions WHERE enabled=1 AND expires>?", (now,)).fetchone()[0]
                    if count >= MAX_SUBSCRIPTIONS:
                        raise EventError(-32025, "ResourceExhausted", limit="subscriptions", max=MAX_SUBSCRIPTIONS)
                if name in {"pipeline.review_ready", "review.continuation_ready"}:
                    another = db.execute("""SELECT 1 FROM subscriptions WHERE owner=? AND run_id=?
                        AND name=? AND id<>? AND enabled=1 AND expires>?""", (self.owner, run_id, name, sub_id, now)).fetchone()
                    if another:
                        raise EventError(-32025, "ResourceExhausted", limit="reviewSubscriptionsPerRun", max=1)
                if not live and name == "pipeline.review_ready" and state not in {"uploaded", "queued", "running"}:
                    raise EventError(-32026, "Unsupported", feature="pastReviewTransition")
                cached = db.execute("""SELECT verified FROM subscriptions WHERE owner=? AND url=?
                    AND secret=? AND verified>? AND enabled=1 AND expires>? LIMIT 1""",
                    (self.owner, url, key, now - 3600, now)).fetchone()
            if cached is None:
                self.verify_callback(sub_id, url, key)
            now = self.clock()
            state = self.access(run_id)
            if state is None:
                raise EventError(-32024, "Forbidden")
            if not live and name == "pipeline.review_ready" and state not in {"uploaded", "queued", "running"}:
                raise EventError(-32026, "Unsupported", feature="pastReviewTransition")

            expires = now + (TTL if ttl is None else min(TTL * 1000, ttl) / 1000)
            previous, rotate_until = None, 0
            if live:
                if old["secret"] != key:
                    previous, rotate_until = old["secret"], now + 300
                elif old["rotate_until"] > now:
                    previous, rotate_until = old["previous"], old["rotate_until"]
            with self.db() as db:
                if not live:
                    db.execute("DELETE FROM subscriptions WHERE id=?", (sub_id,))
                db.execute("""INSERT INTO subscriptions
                      (id,owner,run_id,name,url,secret,previous,rotate_until,starts,expires,verified)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)
                      ON CONFLICT(id) DO UPDATE SET secret=excluded.secret, previous=excluded.previous,
                      rotate_until=excluded.rotate_until, expires=excluded.expires, verified=excluded.verified""",
                      (sub_id, self.owner, run_id, name, url, key, previous, rotate_until,
                       old["starts"] if live else now, expires, cached["verified"] if cached else now))
            self.wake.set()
        return {"id": sub_id, "refreshBefore": iso(expires), "cursor": None, "truncated": False}

    def unsubscribe(self, params):
        sub_id, _, _, _ = self.identity(params, unsubscribe=True)
        with self.delivery_lock, self.db() as db:
            db.execute("DELETE FROM subscriptions WHERE id=? AND owner=?", (sub_id, self.owner))
        return {}

    def active_review(self, run_id, name="pipeline.review_ready"):
        if self.owner is None or self.access(run_id) is None:
            return False
        with self.db() as db:
            return bool(db.execute("""SELECT 1 FROM subscriptions WHERE owner=? AND run_id=?
                AND name=? AND expires>? AND enabled=1""",
                (self.owner, run_id, name, self.clock())).fetchone())

    def delivery_status(self, run_id):
        with self.db() as db:
            rows = db.execute("""SELECT s.name,d.status,count(*) AS count
                FROM deliveries d JOIN subscriptions s ON s.id=d.sub_id
                WHERE s.owner=? AND s.run_id=? GROUP BY s.name,d.status ORDER BY s.name,d.status""",
                (self.owner, run_id)).fetchall()
        return [dict(row) for row in rows]

    def record(self, events):
        now = self.clock()
        changed = False
        with self.db() as db:
            for event in events:
                validate_event(event)
                occurred = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")).timestamp()
                if occurred < now - RETENTION:
                    continue
                inserted = db.execute("INSERT OR IGNORE INTO events VALUES(?,?,?)",
                                      (event["eventId"], occurred, encode(event)))
                if inserted.rowcount:
                    changed = True
                if self.owner is not None:
                    new_delivery = db.execute("""INSERT OR IGNORE INTO deliveries(sub_id,event_id,due)
                        SELECT id,?,? FROM subscriptions WHERE owner=? AND enabled=1 AND expires>?
                        AND starts<=? AND run_id=? AND name=?""",
                        (event["eventId"], now, self.owner, now, occurred, event["data"]["run_id"], event["name"]))
                    changed |= bool(new_delivery.rowcount)
        if changed:
            self.wake.set()

    def purge(self, now):
        with self.db() as db:
            db.execute("DELETE FROM subscriptions WHERE expires<=? OR (? IS NOT NULL AND owner<>?)",
                       (now, self.owner, self.owner))
            db.execute("UPDATE subscriptions SET previous=NULL WHERE rotate_until<=? AND previous IS NOT NULL", (now,))
            db.execute("DELETE FROM events WHERE created<?", (now - RETENTION,))

    def deliver_one(self):
        now = self.clock()
        with self.delivery_lock:
            with self.db() as db:
                row = db.execute("""SELECT d.*,s.url,s.secret,s.previous,s.rotate_until,s.run_id,s.name,e.body
                    FROM deliveries d JOIN subscriptions s ON d.sub_id=s.id JOIN events e ON e.id=d.event_id
                    WHERE d.status='pending' AND d.due<=? AND s.expires>? AND s.enabled=1 AND s.owner=?
                    ORDER BY d.due,e.created,e.id LIMIT 1""", (now, now, self.owner)).fetchone()
            if row is None:
                return False
            state = self.access(row["run_id"])
            if (state is None or self.hosts and webhook_url(row["url"]).hostname not in self.hosts):
                with self.db() as db:
                    db.execute("DELETE FROM subscriptions WHERE id=?", (row["sub_id"],))
                return False

            attempt = row["attempts"] + 1
            status, error = "abandoned", "stale_review"
            if row["name"] != "pipeline.review_ready" or state == "awaiting_judgments":
                try:
                    keys = [row["secret"]]
                    if row["previous"] and row["rotate_until"] > now:
                        keys.append(row["previous"])
                    body, headers = self.signed(row["sub_id"], row["event_id"], json.loads(row["body"]), keys)
                    code, _ = self.send(row["url"], body, headers)
                    error = f"http_{code}"
                except (OSError, ValueError, http.client.HTTPException):
                    code, error = 0, "transport_failed"
                if code == 410:
                    with self.db() as db:
                        db.execute("UPDATE subscriptions SET enabled=0, secret=x'', previous=NULL WHERE id=?", (row["sub_id"],))
                elif 200 <= code < 300:
                    status, error = "acknowledged", None
                elif (code in (0, 408, 425, 429) or 500 <= code <= 599) and attempt < MAX_ATTEMPTS:
                    status = "pending"
            with self.db() as db:
                db.execute("""UPDATE deliveries SET attempts=?,due=?,status=?,last_error=?
                    WHERE sub_id=? AND event_id=?""",
                    (attempt, self.clock() + 30 * 2**(attempt - 1), status, error, row["sub_id"], row["event_id"]))
            return True


class OfflineEventIndex:
    """Keep pipeline journals and tools available when the delivery index cannot open."""
    owner = None

    def __init__(self):
        self.wake = threading.Event()

    def record(self, _events):
        pass

    def active_review(self, _run_id, _name="pipeline.review_ready"):
        return False
