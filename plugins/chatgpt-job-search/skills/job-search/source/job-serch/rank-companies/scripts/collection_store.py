"""Single-writer, run-local collection checkpoints."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

FILENAME = "collector.sqlite"


@contextmanager
def checkpoint(folder, digest, schema):
    path = Path(folder) / FILENAME
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise ValueError("Invalid collection checkpoint file") from None
    else:
        os.close(fd)
    with closing(sqlite3.connect(path, timeout=2)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Collection checkpoint failed SQLite integrity check")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise ValueError("Unknown collection checkpoint schema")
        db.execute("CREATE TABLE IF NOT EXISTS postings (key TEXT PRIMARY KEY, data BLOB NOT NULL, digest TEXT NOT NULL)")
        db.execute("PRAGMA user_version=1")
        db.commit()
        yield CollectionStore(db, digest, schema)


class CollectionStore:
    def __init__(self, db, digest, schema):
        self.db, self.digest, self.schema = db, digest, schema

    def records(self):
        for key, body, fingerprint in self.db.execute(
                "SELECT key,data,digest FROM postings WHERE key LIKE ?", (self.digest+":%",)):
            if hashlib.sha256(body).hexdigest() != fingerprint:
                raise ValueError("Collection checkpoint checksum mismatch")
            row = json.loads(body)
            if row.get("schema") != self.schema or key != row.get("key") or key != f"{self.digest}:{row.get('row_id')}":
                raise ValueError("Collection checkpoint input mismatch")
            yield row

    def write(self, record):
        start = time.perf_counter()
        body = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode()
        serialized = time.perf_counter() - start
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO postings VALUES (?,?,?)",
                            (record["key"], body, hashlib.sha256(body).hexdigest()))
        return len(body), serialized, time.perf_counter() - start - serialized
