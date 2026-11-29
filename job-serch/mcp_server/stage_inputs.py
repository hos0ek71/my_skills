"""Operator-only staging: MCP never accepts local paths or downloads these files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
import uuid

MAX_FILE = 12 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_FILES = 30
MAX_BATCHES = 20
TTL = 24 * 60 * 60
BATCH_ID = re.compile(r"[0-9a-f]{32}")
DEFAULT_DATA = "~/.job-search-mcp"

class StageError(ValueError):
    pass

def private_dir(path, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise StageError("Staging directory must be private, owned by the local operator and not a symlink.")
    return path

def stage_root(root, create=False):
    root = Path(root).expanduser().absolute()
    private_dir(root, create=create)
    return private_dir(root / "staged", create=create)

def read_regular(path, limit, private=False, *, dir_fd=None, owned=False, settle=0):
    # O_NONBLOCK avoids blocking on a FIFO before fstat. Do not follow symlinks.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise StageError("Only regular files are allowed.")
        if private and (st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1):
            raise StageError("Staged files must be private, owned regular files without hard links.")
        if owned and (st.st_uid != os.getuid() or st.st_nlink != 1):
            raise StageError("Input file must be owned by the operator and have no hard links.")
        if settle and time.time_ns() - max(st.st_mtime_ns, st.st_ctime_ns) < settle * 10**9:
            raise UnsettledFile("Input file is still settling.")
        if not 0 < st.st_size <= limit:
            raise StageError("File is empty or exceeds the size limit.")
        data = f.read(limit + 1)
        after = os.fstat(f.fileno())
        if len(data) != st.st_size or stamp(st) != stamp(after):
            raise UnsettledFile("Input file changed while being read.")
        return data

class UnsettledFile(StageError):
    pass


def stamp(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink


def write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def stage_files(root, sources):
    sources = [Path(x).expanduser() for x in sources]
    if not 1 <= len(sources) <= MAX_FILES:
        raise StageError("Select 1–30 HTML files.")
    if any(x.suffix.lower() not in {".html", ".htm"} for x in sources):
        raise StageError("Only .html and .htm files are accepted.")
    if len({x.absolute() for x in sources}) != len(sources):
        raise StageError("Duplicate paths are not allowed.")
    base = stage_root(root, create=True)
    if sum(1 for p in base.iterdir() if BATCH_ID.fullmatch(p.name)) >= MAX_BATCHES:
        raise StageError("Staging quota reached; run --purge-expired or remove your old batches locally.")
    batch = uuid.uuid4().hex
    temp = base / (".pending-" + batch)
    temp.mkdir(mode=0o700)
    try:
        records = []
        total = 0
        for i, source in enumerate(sources, 1):
            data = read_regular(source, min(MAX_FILE, MAX_TOTAL-total), owned=True)
            total += len(data)
            name = f"page-{i:03}.html"
            write_private(temp / name, data)
            records.append({"name": name, "original_name": source.name, "bytes": len(data), "sha256": sha(data)})
        manifest = {"version": 1, "batch_id": batch, "created_at": int(time.time()), "files": records}
        write_private(temp / "manifest.json", json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
        temp.rename(base / batch)  # Only complete snapshots become discoverable.
        return manifest
    finally:
        if temp.exists():
            shutil.rmtree(temp)

def load_staged(root, batch_id):
    if not isinstance(batch_id, str) or not BATCH_ID.fullmatch(batch_id):
        raise StageError("Invalid staged batch ID; local filesystem paths are not accepted.")
    batch = private_dir(stage_root(root) / batch_id)
    try:
        m = json.loads(read_regular(batch / "manifest.json", 256 * 1024, private=True))
        if not isinstance(m, dict) or m.get("version") != 1 or m.get("batch_id") != batch_id:
            raise StageError("Invalid staged manifest.")
        created = m.get("created_at")
        if type(created) is not int or not 0 <= time.time()-created <= TTL:
            raise StageError("Staged batch expired; stage the original files again.")
        records = m.get("files")
        if not isinstance(records, list) or not 1 <= len(records) <= MAX_FILES:
            raise StageError("Invalid staged file count.")
        total, result = 0, []
        for i, record in enumerate(records, 1):
            name = f"page-{i:03}.html"
            if not isinstance(record, dict) or record.get("name") != name:
                raise StageError("Invalid staged filename.")
            original = record.get("original_name")
            if (not isinstance(original, str) or Path(original).name != original
                    or Path(original).suffix.lower() not in {".html", ".htm"}):
                raise StageError("Invalid original filename.")
            data = read_regular(batch / name, min(MAX_FILE, MAX_TOTAL-total), private=True)
            if type(record.get("bytes")) is not int or len(data) != record["bytes"] or sha(data) != record.get("sha256"):
                raise StageError("Staged file hash or size mismatch.")
            total += len(data)
            result.append((original, data))
        return result
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise StageError("Staged batch is missing or unreadable; stage the original files again.") from None

def purge_expired(root):
    base = stage_root(root, create=True)
    count = 0
    for p in base.iterdir():
        if not BATCH_ID.fullmatch(p.name) or p.is_symlink() or not p.is_dir():
            continue
        # A malformed manifest must not cause automatic deletion of an unrelated folder.
        try:
            private_dir(p)
            m = json.loads(read_regular(p / "manifest.json", 256 * 1024, private=True))
            if m.get("batch_id") == p.name and type(m.get("created_at")) is int and time.time()-m["created_at"] > TTL:
                shutil.rmtree(p)
                count += 1
        except (OSError, ValueError, AttributeError):
            continue
    return count

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=os.environ.get("JOB_SEARCH_DATA", DEFAULT_DATA))
    parser.add_argument("--purge-expired", action="store_true")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()
    try:
        if args.purge_expired:
            if args.files:
                parser.error("--purge-expired does not accept files")
            print(json.dumps({"purged_batches": purge_expired(args.data)}))
        else:
            m = stage_files(args.data, args.files)
            print(json.dumps({"batch_id": m["batch_id"], "files": len(m["files"]), "expires_in_hours": 24}, ensure_ascii=False))
            print("ChatGPT: job-search-mcp 로 staged batch " + m["batch_id"] + " 실행해줘.")
    except (StageError, OSError):
        parser.exit(1, "Staging failed: verify file selection, sizes and private data directory permissions.\n")

if __name__ == "__main__":
    main()
