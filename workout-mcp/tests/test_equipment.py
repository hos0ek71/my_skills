import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore
from backend.routines import default_internal, to_internal, to_public, validate
from backend.workbook import Blocked


SLOT = 'pull-b-high-row'
LIFE = 'life-fitness'
NAUTILUS = 'nautilus'
DAY = '2026-10-01'
OPTIONS = {
    'slot_id': SLOT, 'legacy_name': '하이로우', 'default_equipment_id': LIFE,
    'equipment_options': [
        {'id': LIFE, 'label': '라이프 피트니스 (Life Fitness)'},
        {'id': NAUTILUS, 'label': '너틸러스 (Nautilus)'},
    ],
}


def pull_b(routines):
    return next(r for r in routines if r['id'] == 'PULL B')


def configure(routines):
    next(e for e in pull_b(routines)['exercises'] if e['name'] == '하이로우').update(OPTIONS)
    return routines


def test_routines_round_trip_option_metadata_and_reject_reserved_ids():
    public = configure(to_public(default_internal()))
    assert to_public(to_internal(validate(public))) == public
    exercise = next(e for e in pull_b(public)['exercises'] if e['name'] == '하이로우')
    exercise['equipment_options'] = [{'id': 'unspecified', 'label': 'Reserved'}]
    with pytest.raises(Blocked, match='기구'):
        validate(public)


@pytest.fixture
def account(monkeypatch):
    dsn = os.environ.get('WORKOUT_TEST_POSTGRES_DSN')
    if not dsn:
        pytest.skip('requires isolated test Postgres')
    owner = uuid4().hex
    monkeypatch.setattr('backend.postgres_store.owner_key', lambda: owner)
    store = PostgresWorkoutStore(dsn)
    store.initialize()
    return owner, NeonWorkoutService(store)


def apply_options(service):
    proposed = service.propose_routines(configure(service.list_routines()['routines']))
    assert proposed['state'] == 'proposed'
    assert service.apply_routines(proposed['token'])['state'] == 'applied'


def draft_for(service, equipment, weight, *, day=DAY):
    draft_id = f'v1:PULL B:{day}'
    selection = uuid4().hex
    old = service.draft(draft_id)
    sets = [{'id': uuid4().hex, 'weight': str(weight), 'reps': '9', 'unit': 'kg', 'active': True}]
    previous = old['data']['records'][0]['equipment_drafts'] if old['data'] else {}
    variant = {'name': '하이로우', 'slot_id': SLOT, 'selected_equipment_id': equipment,
               'selection_id': selection, 'equipment_drafts': {**previous, equipment: {'done': True, 'sets': sets}}}
    data = {'date': day, 'routine': 'PULL B', 'memo': '', 'records': [variant]}
    revision = service.save_draft(draft_id, old['revision'], data)['revision']
    return {**data, 'draft': {'id': draft_id, 'revision': revision}, 'records': [
        {'name': '하이로우', 'slot_id': SLOT, 'equipment_id': equipment, 'selection_id': selection, 'sets': sets}
    ]}


def test_equipment_only_history_and_same_day_separate_save(account, monkeypatch):
    owner, service = account
    old = service.prepare({'date': DAY, 'routine': 'PULL B', 'records': [
        {'name': '하이로우', 'sets': [{'weight': '90', 'reps': '10'}]}]})
    service.commit(old['token'])
    apply_options(service)
    assert not service.progress(slot_id=SLOT, equipment_id=LIFE)['exercise']['sessions']
    assert service.progress('하이로우')['exercise']['sessions'][0]['date'] == DAY
    for equipment, weight in [(LIFE, 35), (NAUTILUS, 20)]:
        payload = draft_for(service, equipment, weight)
        prepared = service.prepare(payload)
        verified = service.commit(prepared['token'])
        assert verified['preview']['records'][0]['equipment_id'] == equipment
        assert service.commit(prepared['token']) == verified
        assert service.prepare(payload)['state'] == 'duplicate'
    card = next(e for e in service.routine('PULL B')['exercises'] if e['name'] == '하이로우')
    assert {e['id']: e['history']['weight'] for e in card['equipment_options']} == {LIFE: '35', NAUTILUS: '20'}
    assert card['preferred_equipment_id'] == NAUTILUS
    assert service.progress(slot_id=SLOT, equipment_id='unspecified')['exercise']['sessions'][0]['date'] == DAY
    with service.store.connect() as connection:
        assert connection.execute(
            'SELECT count(*) FROM workout_private_equipment_records WHERE owner=%s', (owner,)
        ).fetchone() == (2,)
    monkeypatch.setattr('backend.postgres_store.owner_key', lambda: uuid4().hex)
    with pytest.raises(Blocked):
        service.progress(slot_id=SLOT, equipment_id=LIFE)


def test_selection_switch_and_option_removal_invalidate_token(account):
    _, service = account
    apply_options(service)
    a = draft_for(service, LIFE, 30)
    prepared = service.prepare(a)
    draft_for(service, NAUTILUS, 22)
    with pytest.raises(Blocked):
        service.commit(prepared['token'])
    latest = draft_for(service, LIFE, 30)
    pending = service.prepare(latest)
    routines = service.list_routines()['routines']
    exercise = next(e for e in pull_b(routines)['exercises'] if e['name'] == '하이로우')
    exercise['equipment_options'] = [dict(OPTIONS['equipment_options'][1])]
    exercise['default_equipment_id'] = NAUTILUS
    service.apply_routines(service.propose_routines(routines)['token'])
    with pytest.raises(Blocked):
        service.commit(pending['token'])
    assert service.draft(latest['draft']['id'])['data']['records'][0]['equipment_drafts'][LIFE]['done']


def test_old_editor_cannot_replace_equipment_draft_or_confirm_without_selection(account):
    _, service = account
    apply_options(service)
    payload = draft_for(service, LIFE, 30)
    old = {'date': DAY, 'routine': 'PULL B', 'records': [
        {'name': '하이로우', 'sets': [{'weight': '90', 'reps': '10'}]}]}
    with pytest.raises(Blocked):
        service.prepare(old)
    with pytest.raises(Blocked):
        service.save_draft(payload['draft']['id'], payload['draft']['revision'], old)
    assert service.draft(payload['draft']['id'])['revision'] == payload['draft']['revision']


def test_different_slots_share_preview_but_duplicate_slot_is_rejected(account):
    _, service = account
    routines = configure(service.list_routines()['routines'])
    cable = next(e for e in pull_b(routines)['exercises'] if e['name'] == '케이블 로우')
    cable.update({**OPTIONS, 'slot_id': 'pull-b-cable-row', 'legacy_name': cable['name']})
    service.apply_routines(service.propose_routines(routines)['token'])
    records, selections = [], []
    for name, slot, option in [('하이로우', SLOT, LIFE), ('케이블 로우', cable['slot_id'], LIFE)]:
        sets = [{'id': uuid4().hex, 'weight': '33', 'reps': '9', 'unit': 'kg', 'active': True}]
        selection = uuid4().hex
        records.append({'name': name, 'slot_id': slot, 'selected_equipment_id': option, 'selection_id': selection,
                        'equipment_drafts': {option: {'done': True, 'sets': sets}}})
        selections.append({'name': name, 'slot_id': slot, 'equipment_id': option, 'selection_id': selection, 'sets': sets})
    draft_id = f'v1:PULL B:{DAY}'
    service.save_draft(draft_id, 0, {'date': DAY, 'routine': 'PULL B', 'records': records})
    payload = {'date': DAY, 'routine': 'PULL B', 'records': selections, 'draft': {'id': draft_id, 'revision': 1}}
    with pytest.raises(Blocked, match='두 번'):
        service.prepare({**payload, 'records': [selections[0], {**selections[0], 'equipment_id': NAUTILUS}]})
    with pytest.raises(Blocked, match='허용한'):
        service.prepare({**payload, 'records': [{**selections[0], 'slot_id': cable['slot_id']}]})
    with pytest.raises(Blocked, match='임시 기록'):
        service.prepare({**payload, 'records': [{**selections[0], 'sets': [{**selections[0]['sets'][0], 'weight': '500'}]}]})
    verified = service.commit(service.prepare(payload)['token'])
    assert {r['slot_id'] for r in verified['preview']['records']} == {SLOT, cable['slot_id']}


def test_concurrent_same_equipment_commit_keeps_one_row(account):
    owner, service = account
    apply_options(service)
    payload = draft_for(service, LIFE, 28)
    tokens = [service.prepare(payload)['token'] for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(service.commit, tokens))
    assert {record['message'] for record in results} == {'운동 기록을 저장했습니다.', '이미 저장된 운동 기록입니다.'}
    with service.store.connect() as connection:
        assert connection.execute(
            'SELECT count(*) FROM workout_private_equipment_records WHERE owner=%s', (owner,)
        ).fetchone() == (1,)
    conflict = draft_for(service, LIFE, 45)
    with pytest.raises(Blocked, match='다른 값'):
        service.prepare(conflict)


def test_compatible_read_only_rolls_back_writes_without_losing_data(account):
    _, service = account
    apply_options(service)
    payload = draft_for(service, LIFE, 30)
    token = service.prepare(payload)['token']
    completed = service.commit(token)
    another = draft_for(service, NAUTILUS, 20)
    pending = service.prepare(another)['token']
    readonly_store = PostgresWorkoutStore(service.store.dsn, equipment_read_only=True)
    readonly_store.initialize()
    readonly = NeonWorkoutService(readonly_store)
    assert readonly.commit(token) == completed
    assert readonly.draft(another['draft']['id']) == service.draft(another['draft']['id'])
    assert readonly.progress(slot_id=SLOT, equipment_id=LIFE) == service.progress(slot_id=SLOT, equipment_id=LIFE)
    with pytest.raises(Blocked, match='읽기 전용'):
        readonly.commit(pending)
    with pytest.raises(Blocked, match='읽기 전용'):
        readonly.prepare(another)
    with pytest.raises(Blocked, match='읽기 전용'):
        updated = readonly.draft(another['draft']['id'])
        readonly.save_draft(updated['id'], updated['revision'], {**updated['data'], 'memo': 'new'})
    ordinary = readonly.prepare({'date': DAY, 'routine': 'PULL B', 'records': [
        {'name': '랫풀다운', 'sets': [{'weight': '25', 'reps': '10'}]}]})
    assert readonly.commit(ordinary['token'])['state'] == 'verified'
    assert service.commit(pending)['state'] == 'verified'


def test_legacy_proposal_preserves_options_and_explicit_version_restore_archives_them(account):
    _, service = account
    old = service.list_routines()['routines']
    options = configure(service.list_routines()['routines'])
    service.apply_routines(service.propose_routines(options)['token'])
    assert service.propose_routines(old)['state'] == 'unchanged'
    stored = draft_for(service, LIFE, 30)
    service.commit(service.prepare(stored)['token'])
    original = service.list_routines(version=0)
    assert original['routines'] == old
    service.apply_routines(service.propose_routines(original['restore_routines'])['token'])
    archived = service.progress(slot_id=SLOT, equipment_id=LIFE)['exercise']
    assert archived['archived'] and archived['sessions']
    assert service.draft(stored['draft']['id'])['data']['records'][0]['equipment_drafts'][LIFE]['done']
    service.apply_routines(service.propose_routines(options)['token'])
    assert not service.progress(slot_id=SLOT, equipment_id=LIFE)['exercise']['archived']
