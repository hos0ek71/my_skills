"""Copy workout history from a downloaded Drive workbook into the hosted Neon tables.

The Drive file is only read. Run from `workout-mcp/`:

  python -m scripts.import_drive plan  <downloaded.xlsm> <plan.json>
  python -m scripts.import_drive apply <plan.json> --owner-from-db
  python -m scripts.import_drive apply <plan.json> --issuer <OAuth issuer> --subject <user id>

`apply` reads DATABASE_URL (or --dsn-file), runs in one transaction and stops without changes
when a row for the same account, date and exercise already exists with different content.
"""

import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from backend.workbook import BASE, Blocked, Workbook, num

COLUMNS = 'DEFGHIJK'


def plan(raw):
    """Return rows ready for workout_private_records plus everything that was not imported."""
    book = Workbook(raw)
    parsed = {entry['cell']: entry for entry in book.entries()}
    rows, skipped = [], []
    for i in range(2, book.end + 1):
        day = (BASE + timedelta(days=int(book.value(i, 'A')))).isoformat()
        body, kind, memo = (book.value(i, col).strip() for col in 'CLM')
        for col in COLUMNS:
            text = book.value(i, col)
            if not text.strip():
                continue
            cell = f'{col}{i}'
            entry = parsed.get(cell)
            if entry is None or not entry['reps']:
                skipped.append({'cell': cell, 'date': day, 'text': text, 'reason': '종목·중량·반복수 형식 아님'})
                continue
            record = {
                'name': entry['name'].strip(), 'text': text,
                'weight': num(entry['weight']) if entry['weight'] is not None else None,
                'reps': entry['reps'], 'unit': entry['unit'] or '', 'bodyweight': entry['bodyweight'],
                'source': 'drive-import', 'source_cell': cell, 'kind': kind,
            }
            weight_line = text.splitlines()[1].strip()
            if record['weight'] is None and not record['bodyweight'] and weight_line != '중량 미기록':
                record['note'] = f'중량 해석 실패: {weight_line}'
            rows.append({'date': day, 'exercise': record['name'], 'routine': body or 'drive-import',
                         'memo': memo, 'record': record})
    keys = [(row['date'], row['exercise']) for row in rows]
    duplicates = sorted({f'{d} {n}' for d, n in keys if keys.count((d, n)) > 1})
    if duplicates:
        raise Blocked('같은 날짜에 같은 종목이 두 번 있습니다: ' + ', '.join(duplicates))
    return {'rows': rows, 'skipped': skipped}


def resolve_owner(connection, issuer=None, subject=None):
    if issuer or subject:
        if not (issuer and subject):
            raise Blocked('--issuer 와 --subject 를 함께 지정하세요.')
        from backend.postgres_store import owner_for
        return owner_for(issuer, subject)
    from psycopg import sql

    owners = {row[0] for table in ('workout_private_records', 'workout_private_drafts',
                                   'workout_private_confirmations')
              for row in connection.execute(sql.SQL('SELECT DISTINCT owner FROM {}').format(sql.Identifier(table))).fetchall()}
    if len(owners) != 1:
        raise Blocked(f'DB 계정이 정확히 하나가 아닙니다({len(owners)}개). --issuer/--subject 로 지정하세요.')
    return owners.pop()


def apply(connection, rows, owner):
    """Insert rows for one account in a single transaction and return (inserted, unchanged)."""
    from psycopg.types.json import Jsonb

    with connection.transaction():
        connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (owner,))
        existing = {
            (day.isoformat(), name): record for day, name, record in connection.execute(
                'SELECT workout_date, exercise, record FROM workout_private_records WHERE owner=%s', (owner,),
            ).fetchall()
        }
        new_rows, unchanged = [], 0
        for row in rows:
            previous = existing.get((row['date'], row['exercise']))
            if previous is None:
                new_rows.append(row)
            elif previous == row['record']:
                unchanged += 1
            else:
                raise Blocked(f"이미 다른 기록이 있습니다: {row['date']} {row['exercise']}")
        with connection.cursor() as cursor:
            cursor.executemany(
                'INSERT INTO workout_private_records (owner, workout_date, exercise, routine, memo, record) '
                'VALUES (%s,%s,%s,%s,%s,%s)',
                [(owner, r['date'], r['exercise'], r['routine'], r['memo'], Jsonb(r['record'])) for r in new_rows],
            )
        stored = {
            (day.isoformat(), name): record for day, name, record in connection.execute(
                'SELECT workout_date, exercise, record FROM workout_private_records WHERE owner=%s', (owner,),
            ).fetchall()
        }
        if any(stored.get((r['date'], r['exercise'])) != r['record'] for r in rows):
            raise Blocked('저장 후 재조회 결과가 계획과 다릅니다.')
    return len(new_rows), unchanged


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    make = commands.add_parser('plan')
    make.add_argument('workbook', type=Path)
    make.add_argument('output', type=Path)
    run = commands.add_parser('apply')
    run.add_argument('plan', type=Path)
    run.add_argument('--dsn-file', type=Path)
    who = run.add_mutually_exclusive_group(required=True)
    who.add_argument('--owner-from-db', action='store_true')
    who.add_argument('--issuer')
    run.add_argument('--subject')
    args = parser.parse_args(argv)

    if args.command == 'plan':
        result = plan(args.workbook.read_bytes())
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=1))
        days = sorted({row['date'] for row in result['rows']})
        print(f"가져올 기록 {len(result['rows'])}개 ({days[0]} ~ {days[-1]}), 제외 {len(result['skipped'])}개")
        for row in result['rows']:
            if 'note' in row['record']:
                print(f"  중량 빈칸: {row['date']} {row['exercise']} ({row['record']['note']})")
        for item in result['skipped']:
            print(f"  제외: {item['date']} {item['cell']} {item['reason']}")
        return 0

    import psycopg

    dsn = args.dsn_file.read_text().strip() if args.dsn_file else os.environ.get('DATABASE_URL')
    if not dsn:
        raise SystemExit('DATABASE_URL 또는 --dsn-file 이 필요합니다.')
    rows = json.loads(args.plan.read_text())['rows']
    with psycopg.connect(dsn, connect_timeout=10) as connection:
        owner = resolve_owner(connection, None if args.owner_from_db else args.issuer, args.subject)
        inserted, unchanged = apply(connection, rows, owner)
    print(f'추가 {inserted}개, 이미 같은 기록 {unchanged}개')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Blocked as error:
        sys.exit(f'중단: {error}')
