from uuid import uuid4

from psycopg.types.json import Jsonb

from test_equipment import account, apply_options, draft_for, LIFE, NAUTILUS

ROUTINE = 'PULL B'
TODAY = '2026-10-10'


def last(service):
    return next(r for r in service.open()['routines'] if r['id'] == ROUTINE)


def ordinary(day, routine=ROUTINE, name='랫풀다운'):
    return {'routine': routine, 'date': day, 'records': [
        {'name': name, 'sets': [{'weight': '34', 'reps': '10', 'unit': 'kg'}]},
    ]}


def save(service, payload):
    preview = service.prepare(payload)
    assert preview['state'] == 'prepared', preview
    return service.commit(preview['token'])


def test_equipment_only_date_and_ordinary_precedence_across_real_tables(account, monkeypatch):
    owner, service = account
    monkeypatch.setattr('backend.neon_service.today', lambda: TODAY)
    apply_options(service)
    assert last(service)['last_workout_status'] == 'no_history'
    save(service, ordinary('2026-10-01'))
    assert last(service)['last_workout_date'] == '2026-10-01'
    save(service, draft_for(service, LIFE, 31, day='2026-10-04'))
    assert last(service)['last_workout_date'] == '2026-10-04'
    assert last(service)['days_since_last_workout'] == 6

    # The selected option and unconfirmed draft must not change the performed date.
    pending = service.prepare(draft_for(service, NAUTILUS, 24, day='2026-10-09'))
    assert pending['state'] == 'prepared'
    save(service, draft_for(service, NAUTILUS, 22, day='2026-10-12'))
    save(service, ordinary('2026-10-13'))
    save(service, ordinary('2026-10-08', 'PULL A', '티바로우'))
    with service.store.connect() as connection:
        connection.execute(
            'INSERT INTO workout_private_records (owner,workout_date,exercise,routine,memo,record) VALUES (%s,%s,%s,%s,%s,%s)',
            (owner, '2026-10-10', '이관 종목', ROUTINE, '', Jsonb({'source': 'drive-import'})),
        )
        connection.execute(
            'INSERT INTO workout_private_equipment_records (owner,workout_date,slot_id,equipment_id,routine,memo,record) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s)',
            (owner, '2026-10-10', 'other-routine-slot', LIFE, 'PULL A', '', Jsonb({'name': '합성'})),
        )
    with monkeypatch.context() as other_account:
        other = uuid4().hex
        other_account.setattr('backend.postgres_store.owner_key', lambda: other)
        apply_options(service)
        save(service, ordinary('2026-10-10'))
        save(service, draft_for(service, LIFE, 37, day='2026-10-09'))
        assert last(service)['last_workout_date'] == TODAY

    assert last(service)['last_workout_date'] == '2026-10-04'
    save(service, ordinary('2026-10-07'))
    assert last(service)['last_workout_date'] == '2026-10-07'
    assert last(service)['days_since_last_workout'] == 3
