"""Categorize an observed synthetic detection without printing or excluding it."""
import hashlib
import json
import sys

FIXTURE_DIGEST = '4e4394b070bcc0c22d22b814987b56bf8f4ec9b95a84f9569c6f27e85da42b59'
FIXTURE_PATH = 'job-serch/mcp_server/test_runner.py'


def reviewed_count(rows, digest=FIXTURE_DIGEST):
    count = 0
    for row in rows:
        if not isinstance(row, dict) or row.get('DetectorName') != 'URI' or row.get('Verified') is not False:
            continue
        metadata = row.get('SourceMetadata', {}).get('Data', {})
        path = (metadata.get('Git') or metadata.get('Filesystem') or {}).get('file', '')
        value = row.get('Raw')
        if (isinstance(path, str) and (path == FIXTURE_PATH or path.endswith('/' + FIXTURE_PATH))
                and isinstance(value, str) and hashlib.sha256(value.encode()).hexdigest() == digest):
            count += 1
    return count


def records(log):
    for line in log:
        try:
            yield json.loads(line)
        except ValueError:
            continue


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8', errors='replace') as log:
        count = reviewed_count(records(log))
    if count:
        print(f'  FALSE POSITIVE reviewed synthetic fixture ({count}, scanner exit preserved)')
