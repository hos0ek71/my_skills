"""Inspect Git Index or worktree contents without printing private values."""
import argparse
import io
import os
import re
import stat
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

MAX_BLOB = 16 * 1024 * 1024
PRIVATE_EXTENSIONS = {'.docx', '.docm', '.pdf', '.xlsx', '.xlsm', '.csv', '.db', '.sqlite', '.sqlite3',
                      '.pem', '.key', '.p12', '.pfx'}
RULES = {
    'personal-path': rb'/Users/[a-zA-Z0-9_][a-zA-Z0-9_.-]*/',
    'notion-reference': rb'(?:collection://|(?:app\.)?notion\.(?:so|com|site)/[^\s<>"]*)'
                        rb'(?<![a-f0-9])(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})(?![a-f0-9])',
    'workout-host': rb'(?<![a-z0-9-])(?!example-test\.clerk\.)[a-z0-9-]+\.(?:clerk\.accounts\.dev|vercel\.app|neon\.tech)\b',
}


def inspect(name, data, depth=0):
    path = PurePosixPath(name.casefold())
    if (path.suffix in PRIVATE_EXTENSIONS or '.security-local' in path.parts
            or any(part in {'job-search-input', 'job-search-inputs', '.job-search-mcp'} for part in path.parts)
            or path.name in {'id_rsa', 'id_ed25519', 'local.json', 'credentials.json'}
            or path.name.endswith('.local.json')
            or (path.name.startswith('.env') and path.name != '.env.example')):
        return {'private-file'}
    if path.suffix != '.zip':
        return {label for label, pattern in RULES.items() if re.search(pattern, data, re.IGNORECASE)}
    if depth:
        return {'uninspectable-archive'}
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if (len(members) > 1000 or sum(entry.file_size for entry in members) > MAX_BLOB
                    or len(set(archive.namelist())) != len(members)):
                return {'uninspectable-archive'}
            findings = set()
            for entry in members:
                member = PurePosixPath(entry.filename)
                if member.is_absolute() or '..' in member.parts or stat.S_ISLNK(entry.external_attr >> 16):
                    findings.add('uninspectable-archive')
                elif not entry.is_dir():
                    findings.update(inspect(entry.filename, archive.read(entry), depth + 1))
            return findings
    except (BadZipFile, OSError, RuntimeError, ValueError):
        return {'uninspectable-archive'}


def git(root, *args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root)


def index_entries(root, findings):
    for entry in filter(None, git(root, "ls-files", "--stage", "-z").split(b"\0")):
        meta, name = entry.split(b"\t", 1)
        mode, oid, stage = meta.split()
        if stage != b"0" or oid.strip(b"0") == b"":
            findings["uninspectable-index-entry"] += 1
        elif mode == b"120000":
            findings["symlink"] += 1
        elif mode in {b"100644", b"100755"}:
            yield Path(os.fsdecode(name)), oid
        # Gitlinks are covered by the release provenance review.


def history_entries(root, findings):
    seen = set()
    for commit in git(root, "rev-list", "--all", "--reflog").splitlines():
        for entry in filter(None, git(root, "ls-tree", "-r", "-z", os.fsdecode(commit)).split(b"\0")):
            if entry in seen:
                continue
            seen.add(entry)
            meta, name = entry.split(b"\t", 1)
            mode, kind, oid = meta.split()
            if mode == b"120000":
                findings["symlink"] += 1
            elif kind == b"blob":
                yield Path(os.fsdecode(name)), oid


def git_contents(root, entries, findings):
    with subprocess.Popen(["git", "--no-replace-objects", "cat-file", "--batch-command"],
                          cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as objects:
        for path, oid in entries:
            objects.stdin.write(b"info " + oid + b"\n")
            objects.stdin.flush()
            header = objects.stdout.readline().split()
            if len(header) != 3 or header[1] != b"blob" or int(header[2]) > MAX_BLOB:
                findings["uninspectable-git-blob"] += 1
                continue
            size = int(header[2])
            objects.stdin.write(b"contents " + oid + b"\n")
            objects.stdin.flush()
            if objects.stdout.readline().split() != header:
                raise OSError("Inconsistent Git object metadata")
            data = objects.stdout.read(size)
            if len(data) != size or objects.stdout.read(1) != b"\n":
                raise OSError("Truncated Git object")
            yield path, data
        objects.stdin.close()
        if objects.wait():
            raise OSError("Git object reader failed")


def worktree_contents(root, findings):
    gitlinks = {entry.split(b"\t", 1)[1] for entry in
                git(root, "ls-files", "--stage", "-z").split(b"\0") if entry.startswith(b"160000 ")}
    paths = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z").split(b"\0")
    for raw in sorted(set(paths) - gitlinks - {b""}):
        path = Path(os.fsdecode(raw))
        if any((root / parent).is_symlink() for parent in path.parents):
            findings["symlink"] += 1
            continue
        try:
            fd = os.open(root / path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as source:
                if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                    findings["uninspectable-worktree-file"] += 1
                    continue
                data = source.read(MAX_BLOB + 1)
        except FileNotFoundError:
            continue  # Index still checks the staged bytes of a worktree deletion.
        except OSError:
            findings["uninspectable-worktree-file"] += 1
            continue
        if len(data) > MAX_BLOB:
            findings["uninspectable-worktree-file"] += 1
            continue
        yield path, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("index", "worktree", "history"), default="worktree")
    parser.add_argument("--snapshot", type=Path)
    options = parser.parse_args()
    if options.source == "history" and options.snapshot is not None:
        parser.error("--snapshot only supports index and worktree")
    findings = Counter()
    try:
        root = Path(os.fsdecode(git(None, "rev-parse", "--show-toplevel").removesuffix(b"\n")))
        if options.snapshot is not None:
            options.snapshot.mkdir(mode=0o700)
        if options.source == "worktree":
            contents = worktree_contents(root, findings)
        else:
            if options.source == "history" and git(root, "rev-parse", "--is-shallow-repository").strip() == b"true":
                findings["uninspectable-shallow-history"] += 1
            entries = history_entries if options.source == "history" else index_entries
            contents = git_contents(root, entries(root, findings), findings)
        for path, data in contents:
            findings.update(inspect(path.as_posix(), data))
            if options.snapshot is not None:
                target = options.snapshot / path
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                target.write_bytes(data)
    except (OSError, ValueError, subprocess.SubprocessError):
        findings["uninspectable-source"] += 1
    for label, count in sorted(findings.items()):
        print(f"{label}: {count}")
    if any(label.startswith("uninspectable-") for label in findings):
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
