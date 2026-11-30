"""Inspect tracked paths and selected literals without printing private values."""
import io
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
    'notion-reference': rb'(?:collection://|notion\.so/(?:[^/\s]+/)?)\b[a-f0-9]{8}[-a-f0-9]{24,28}\b',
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


def main():
    findings = Counter()
    tracked = subprocess.check_output(['git', 'ls-files', '--stage', '-z']).split(b'\0')
    for entry in filter(None, tracked):
        data, raw_path = entry.split(b'\t', 1)
        if data.startswith(b'160000 '):  # Gitlinks are tracked separately in the release provenance review.
            continue
        name = raw_path.decode(errors='surrogateescape')
        path = Path(name)
        if path.is_symlink():
            findings['symlink'] += 1
        elif not path.is_file() or path.stat().st_size > MAX_BLOB:
            findings['uninspectable-file'] += 1
        else:
            findings.update(inspect(name, path.read_bytes()))
    for label, count in sorted(findings.items()):
        print(f'{label}: {count}')
    return 1 if findings else 0


if __name__ == '__main__':
    raise SystemExit(main())
