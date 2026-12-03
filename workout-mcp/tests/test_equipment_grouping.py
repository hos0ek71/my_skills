from copy import deepcopy
from uuid import uuid4

import pytest

from test_equipment import account, apply_options, configure, LIFE, NAUTILUS
from backend.workbook import Blocked


LIFE_ROW = '라이프 피트니스 하이로우'
DAY = '2026-10-03'


def plan(service, routine='PULL B'):
    routines = service.list_routines()['routines']
    return routines, next(r for r in routines if r['id'] == routine)['exercises']


def named_row(exercises, name):
    return next(row for row in exercises if row['name'] == name)


def legacy_payload(name=LIFE_ROW):
    return {'routine': 'PULL B', 'date': DAY, 'records': [
        {'name': name, 'sets': [{'weight': '77', 'reps': '8', 'unit': 'kg'}]}
    ]}


def commit(service, proposal):
    assert proposal['state'] == 'proposed', proposal
    result = service.apply_routines(proposal['token'])
    assert result['state'] == 'applied'


def set_legacy_rows(service, *names):
    routines, exercises = plan(service)
    template = named_row(exercises, '하이로우')
    index = exercises.index(template)
    exercises[index:index + 1] = [{**template, 'name': name} for name in names]
    token = service.store.propose_routines(service.list_routines()['version'], routines, '합성 기존 루틴', {'lines': []})
    service.apply_routines(token)


def test_normal_addition_groups_existing_branded_card_and_keeps_legacy(account):
    _, service = account
    # An account that already had this branded name before automatic proposals.
    set_legacy_rows(service, LIFE_ROW)
    completed = service.prepare(legacy_payload())['token']
    saved = service.commit(completed)
    pending = service.prepare({**legacy_payload(), 'date': '2026-10-04'})['token']
    routines, exercises = plan(service)
    legacy = named_row(exercises, LIFE_ROW)
    already = deepcopy(routines)
    alternative = deepcopy(routines)
    alternative[0]['note'] = '합성 기존 제안'
    stale = service.propose_routines(alternative)
    exercises.append({**legacy, 'name': '너틸러스 하이로우'})

    proposed = service.propose_routines(routines)
    assert proposed['state'] == 'proposed'
    assert service.list_routines()['routines'] == already
    commit(service, proposed)
    _, after = plan(service)
    assert [row['name'] for row in after] == [row['name'] for row in next(
        r for r in already if r['id'] == 'PULL B')['exercises']]
    grouped = named_row(after, LIFE_ROW)
    assert grouped['display_name'] == '하이로우'
    assert [o['id'] for o in grouped['equipment_options']] == [LIFE, NAUTILUS]
    assert any('너틸러스' in line and '77' not in line for line in proposed['lines'])
    assert all(grouped[key] == legacy[key] for key in ('sets', 'reps_min', 'reps_max', 'rest_seconds'))
    assert service.commit(completed) == saved
    with pytest.raises(Blocked):
        service.commit(pending)
    with pytest.raises(Blocked):
        service.apply_routines(stale['token'])
    slot = grouped['slot_id']
    assert service.progress(LIFE_ROW)['exercise']['sessions'][0]['date'] == DAY
    assert service.progress(slot_id=slot, equipment_id='unspecified')['exercise']['sessions'][0]['date'] == DAY
    assert not service.progress(slot_id=slot, equipment_id=LIFE)['exercise']['sessions']
    assert not service.progress(slot_id=slot, equipment_id=NAUTILUS)['exercise']['sessions']


def test_registered_aliases_are_deduplicated_and_custom_ids_are_kept(account):
    _, service = account
    apply_options(service)
    routines, exercises = plan(service)
    row = named_row(exercises, '하이로우')
    row['equipment_options'][0]['id'] = 'constructor'
    row['default_equipment_id'] = 'constructor'
    commit(service, service.propose_routines(routines))
    routines, exercises = plan(service)
    before = deepcopy(exercises)
    row = named_row(exercises, '하이로우')
    for alias in ('라이프 피트니스 하이로우', '  HIGH   ROW ( Life Fitness ) ', 'Nautilus High Row'):
        exercises.append({k: row[k] for k in ('sets', 'reps_min', 'reps_max', 'rest_seconds')} | {'name': alias})
    result = service.propose_routines(routines)
    assert result['state'] == 'unchanged', result
    assert result['lines']
    assert plan(service)[1] == before


def test_second_exercise_and_unregistered_ordinary_name(account):
    _, service = account
    routines, rows = plan(service, 'PULL A')
    # Default PULL A has no Lat Pulldown, so the first explicit brand creates a single-option slot.
    exercise = {'name': 'Lat Pulldown (Life Fitness)', 'sets': 3, 'reps_min': 8, 'reps_max': 12, 'rest_seconds': 90}
    rows.append(exercise)
    commit(service, service.propose_routines(routines))
    routines, rows = plan(service, 'PULL A')
    rows.extend({**exercise, 'name': name} for name in
                ('랫풀다운 (너틸러스)', '라이프 피트니스 숄더프레스', '클로즈 그립 하이로우'))
    commit(service, service.propose_routines(routines))
    _, result = plan(service, 'PULL A')
    grouped = named_row(result, exercise['name'])
    assert grouped['display_name'] == '랫풀다운'
    assert [o['id'] for o in grouped['equipment_options']] == [LIFE, NAUTILUS]
    assert 'slot_id' not in named_row(result, '라이프 피트니스 숄더프레스')
    assert 'slot_id' not in named_row(result, '클로즈 그립 하이로우')
    assert 'slot_id' not in named_row(plan(service)[1], '랫풀다운')


@pytest.mark.parametrize(('name', 'changes'), [
    ('Nautilus High Row Plus', {}),
    ('Unknown High Row', {}),
    ('너틸러스 하이로우', {'sets': 1}),
])
def test_ambiguous_addition_does_not_propose_partial_changes(account, name, changes):
    _, service = account
    routines, exercises = plan(service)
    before = deepcopy(routines)
    exercises.append({**named_row(exercises, '하이로우'), 'name': name, **changes})
    routines[0]['note'] = '이 변경도 확인 전까지 적용하지 않음'
    result = service.propose_routines(routines)
    assert result['state'] == 'error' and 'token' not in result and result['warnings']
    assert service.list_routines()['routines'] == before


def test_existing_multiple_targets_and_concurrent_explicit_options_require_confirmation(account):
    _, service = account
    set_legacy_rows(service, LIFE_ROW, '하이로우')
    routines, rows = plan(service)
    template = named_row(rows, LIFE_ROW)
    rows.append({**template, 'name': '너틸러스 하이로우'})
    result = service.propose_routines(routines)
    assert result['state'] == 'error' and '여러 개' in result['warnings'][0]

    commit(service, service.propose_routines(service.list_routines(version=0)['routines']))
    apply_options(service)
    routines, rows = plan(service)
    target = named_row(rows, '하이로우')
    plain = {k: target[k] for k in ('sets', 'reps_min', 'reps_max', 'rest_seconds')}
    target['equipment_options'] = []
    del target['default_equipment_id']
    rows.append({**plain, 'name': '너틸러스 하이로우'})
    blocked = service.propose_routines(routines)
    assert blocked['state'] == 'error' and 'token' not in blocked
    rows.pop()
    commit(service, service.propose_routines(routines))
    routines, rows = plan(service)
    rows.append({**plain, 'name': '너틸러스 하이로우'})
    assert service.propose_routines(routines)['state'] == 'error'


@pytest.mark.parametrize('ambiguous_archive', [False, True])
def test_unique_archived_equipment_id_is_reused(account, ambiguous_archive):
    _, service = account
    if ambiguous_archive:
        apply_options(service)
    routines = deepcopy(configure(service.list_routines()['routines']))
    rows = next(r for r in routines if r['id'] == 'PULL B')['exercises']
    high = named_row(rows, '하이로우')
    original = high['equipment_options'].pop()
    # Replace the existing preset before writing records to model a previously configured custom ID.
    high['equipment_options'].append({**original, 'id': 'nautilus-custom'})
    commit(service, service.propose_routines(routines))
    slot = high['slot_id']
    option = 'nautilus-custom'
    selection = uuid4().hex
    sets = [{'id': 'set-1', 'weight': '55', 'reps': '9', 'unit': 'kg', 'active': True}]
    key = f'v1:PULL B:{DAY}'
    payload = legacy_payload('하이로우')
    revision = service.save_draft(key, 0, {**payload, 'records': [{
        'name': '하이로우', 'slot_id': slot, 'selected_equipment_id': option, 'selection_id': selection,
        'equipment_drafts': {option: {'sets': sets, 'done': True}},
    }]})['revision']
    service.commit(service.prepare({**payload, 'draft': {'id': key, 'revision': revision}, 'records': [{
        'name': '하이로우', 'slot_id': slot, 'equipment_id': option, 'selection_id': selection, 'sets': sets,
    }]})['token'])
    routines, rows = plan(service)
    named_row(rows, '하이로우')['equipment_options'].pop()
    commit(service, service.propose_routines(routines))

    routines, rows = plan(service)
    high = named_row(rows, '하이로우')
    rows.append({k: high[k] for k in ('sets', 'reps_min', 'reps_max', 'rest_seconds')} | {'name': 'Nautilus High Row'})
    proposed = service.propose_routines(routines)
    if ambiguous_archive:
        assert proposed['state'] == 'error' and '보관된 기구 ID' in proposed['warnings'][0]
    else:
        commit(service, proposed)
        assert named_row(plan(service)[1], '하이로우')['equipment_options'][-1]['id'] == option
        assert service.progress(slot_id=slot, equipment_id=option)['exercise']['sessions'][0]['date'] == DAY


@pytest.mark.parametrize('intent', ['add', 'restore', 'changed_restore'])
def test_historical_layout_only_bypasses_grouping_for_explicit_restore(account, intent):
    _, service = account
    other = '너틸러스 하이로우'
    set_legacy_rows(service, LIFE_ROW, other)
    old_version = service.list_routines()['version']
    routines, rows = plan(service)
    rows.remove(named_row(rows, other))
    commit(service, service.propose_routines(routines))
    archived = service.list_routines(version=old_version)

    if intent == 'add':
        proposal = service.propose_routines(archived['routines'])
        commit(service, proposal)
        _, rows = plan(service)
        assert all(row['name'] != other for row in rows)
        assert {o['id'] for o in named_row(rows, LIFE_ROW)['equipment_options']} == {LIFE, NAUTILUS}
    elif intent == 'restore':
        proposal = service.propose_routines(archived['restore_routines'])
        commit(service, proposal)
        assert service.list_routines()['routines'] == archived['routines']
    else:
        request = archived['restore_routines']
        request[0]['note'] = '복원 후 변경'
        with pytest.raises(Blocked, match='복원'):
            service.propose_routines(request)
        assert service.list_routines()['version'] == old_version + 1
