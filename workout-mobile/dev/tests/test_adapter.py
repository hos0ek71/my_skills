"""HTTP integration tests against a fresh synthetic cluster and the real Workout services."""
from pathlib import Path
import tempfile

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from dev.server import make_app, synthetic_actor


def local_client(api):
    return TestClient(api, base_url='http://127.0.0.1:8765', client=('127.0.0.1', 48512))


@pytest.fixture
def client(monkeypatch):
    # A broken external binding must be irrelevant to the disposable fixture.
    monkeypatch.setenv('DATABASE_URL', 'postgresql://unusable.invalid/no')
    with local_client(make_app(review=True, chat=True)) as http:
        yield http


def tool(client, name, **arguments):
    response = client.post('/api/tool', json={'name': name, 'arguments': arguments})
    assert response.status_code == 200, response.text
    return response.json()['structuredContent']


def post(client, route, body):
    response = client.post('/api/' + route, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_local_boundaries_and_feature_flags():
    app = make_app()
    with local_client(app) as http:
        folder = Path(conninfo_to_dict(app.state.service.store.dsn)['host'])
        assert folder.parent == Path(tempfile.gettempdir()) and folder.stat().st_mode & 0o077 == 0
        assert http.get('/dev/status').json() == {'chat': 'disabled', 'review': False, 'synthetic': True}
        for route in ('/api/agent/chat', '/api/agent/confirm', '/api/routine-review/analyze', '/mcp'):
            assert http.post(route, json={}).status_code == 404
        assert http.get('/dev/status', headers={'Host': 'public.example'}).status_code == 403
        assert http.get('/dev/status', headers={'Origin': 'https://other.example'}).status_code == 403
        assert http.get('/dev/status', headers={'Host': '10.0.2.2:8765'}).status_code == 200
        external = TestClient(app, base_url='http://localhost', client=('192.0.2.1', 39012))
        assert external.get('/dev/status').status_code == 403
    assert not folder.exists()


@pytest.mark.parametrize('variable', ['PGSERVICE', 'PGHOSTADDR', 'PGPASSWORD'])
def test_imported_factory_rejects_inherited_libpq_settings(monkeypatch, variable):
    monkeypatch.setenv(variable, 'unusable')
    with pytest.raises(RuntimeError, match=r'PG\*'):
        with local_client(make_app()):
            pytest.fail('adapter started with ambient libpq routing or credentials')


def test_closed_tool_surface_and_store_failure(client, monkeypatch):
    assert client.post('/api/tool', json={'name': 'connect'}).status_code == 400
    assert client.post('/api/tool', json={'name': 'list_routines', 'arguments': {'dsn': 'ignored'}}).status_code == 400
    assert client.post('/api/agent/chat', json={'message': 'x' * 9000}).status_code == 413
    def unavailable():
        raise psycopg.OperationalError('internal synthetic failure')
    monkeypatch.setattr(client.app.state.service.store, 'connect', unavailable)
    response = client.post('/api/tool', json={'name': 'get_draft', 'arguments': {'id': 'fixture'}})
    assert response.status_code == 200
    result = response.json()['structuredContent']
    assert result['state'] == 'error' and 'DB 조회 실패' in result['error']
    assert 'internal synthetic failure' not in response.text


def test_draft_save_preview_confirmation_and_duplicate(client):
    opened = tool(client, 'open_workout')
    day = opened['date']
    assert len(opened['routines']) == 6
    draft_id = f'v1:PUSH A:{day}'
    name = '바벨 인클라인 벤치프레스'
    exercise = {'name': name, 'done': True, 'sets': [{'weight': '48', 'unit': 'kg', 'reps': '8'}]}
    data = {'routine': 'PUSH A', 'date': day, 'records': [exercise]}
    assert tool(client, 'get_draft', id=draft_id)['revision'] == 0
    assert tool(client, 'save_draft', id=draft_id, revision=0, data=data)['revision'] == 1
    assert tool(client, 'get_draft', id=draft_id)['data'] == data
    assert tool(client, 'save_draft', id=draft_id, revision=0, data={**data, 'memo':'충돌'})['state'] == 'error'
    invalid = {**data, 'records': [{**exercise, 'sets': [{'weight':'48', 'reps':'-1'}]}]}
    assert tool(client, 'prepare_save', payload=invalid)['state'] == 'error'
    prepared = tool(client, 'prepare_save', payload=data)
    sessions = lambda: tool(client, 'get_progress', exercise=name)['exercise']['sessions']
    assert day not in [row['date'] for row in sessions()]
    receipt = tool(client, 'commit_save', token=prepared['token'])
    assert receipt['state'] == 'verified'
    assert tool(client, 'commit_save', token=prepared['token']) == receipt
    assert tool(client, 'prepare_save', payload=data)['state'] == 'duplicate'
    assert sessions()[-1]['date'] == day
    with synthetic_actor():
        expected = client.app.state.service.progress(exercise=name)
    assert tool(client, 'get_progress', exercise=name) == expected


def test_equipment_history_drafts_and_commit_are_separate(client):
    day = tool(client, 'open_workout')['date']
    slot = 'pull-b-high-row'
    draft_id = f'v1:PULL B:{day}'
    brands = ('life-fitness', 'nautilus')
    history = lambda brand: tool(client, 'get_progress', slot_id=slot, equipment_id=brand)['exercise']['sessions']
    assert history(brands[0])[-1]['weights'] != history(brands[1])[-1]['weights']
    variants = {}
    for revision, (brand, weight) in enumerate(zip(brands, ['40', '25'], strict=True)):
        sets = [{'id': 's1', 'weight':weight, 'reps':'10', 'unit':'kg', 'active':True}]
        variants[brand] = {'done':True, 'sets':sets}
        row = {'name':'하이로우', 'slot_id':slot, 'selected_equipment_id':brand, 'selection_id':brand,
               'equipment_drafts':variants.copy()}
        data = {'routine':'PULL B', 'date':day, 'records':[row]}
        saved = tool(client, 'save_draft', id=draft_id, revision=revision, data=data)
        payload = {**data, 'draft':{'id':draft_id, 'revision':saved['revision']},
                   'records':[{'name':'하이로우', 'slot_id':slot, 'equipment_id':brand,
                               'selection_id':brand, 'sets':sets}]}
        preview = tool(client, 'prepare_save', payload=payload)
        assert tool(client, 'commit_save', token=preview['token'])['state'] == 'verified'
    assert list(tool(client, 'get_draft', id=draft_id)['data']['records'][0]['equipment_drafts']) == list(brands)
    assert [history(brand)[-1]['weights'] for brand in brands] == ['40 kg','25 kg']


def test_routine_restore_requires_current_version_and_preview(client):
    old = tool(client, 'list_routines', version=0)
    current = old['current_version']
    params = {'routines': old['restore_routines'], 'note':'합성 복원'}
    assert tool(client, 'propose_routine_change', **params, expected_version=current-1)['state'] == 'error'
    proposal = tool(client, 'propose_routine_change', **params, expected_version=current)
    assert proposal['state'] == 'proposed' and tool(client, 'list_routines')['version'] == current
    competing = tool(client, 'propose_routine_change', **params, expected_version=current)
    result = tool(client, 'apply_routine_change', token=proposal['token'])
    assert result['state'] == 'applied' and result['version'] == current+1
    assert tool(client, 'apply_routine_change', token=proposal['token'])['already_applied']
    stale = tool(client, 'apply_routine_change', token=competing['token'])
    assert stale['state'] == 'error' and '루틴이 바뀌었습니다' in stale['error']


def test_real_review_candidates_cancel_approve_and_replay(client):
    prefix = 'routine-review/'
    report = post(client, prefix+'analyze', {'routine':'PUSH B',
                  'profile':{'goal':'hypertrophy','priority':'chest','weekly_plan':['PUSH B']}})
    assert len(report['axes']) == 6
    assert len(report['candidates']) >= 1 and report['source'] == 'local'
    select = {'analysis_id': report['analysis_id'], 'selected_ids':[report['candidates'][0]['id']]}
    preview = post(client, prefix+'preview', {**select, 'selection_revision':0})
    stale = client.post('/api/routine-review/cancel', json={'analysis_id':report['analysis_id'],
                                                             'selection_revision':0})
    assert stale.status_code == 409
    canceled = post(client, prefix+'cancel', {'analysis_id':report['analysis_id'],
                                               'selection_revision':preview['selection_revision']})
    assert client.post('/api/agent/confirm', json={'proposal_token':preview['result']['token']}).status_code in (404,409)
    next_preview = post(client, prefix+'preview', {**select, 'selection_revision':canceled['selection_revision']})
    token = next_preview['result']['token']
    assert tool(client, 'apply_routine_change', token=token)['state'] == 'error'
    assert post(client, 'agent/confirm', {'proposal_token':token})['version'] == report['base_version']+1
    assert post(client, 'agent/confirm', {'proposal_token':token})['already_applied']


def test_chat_fixture_uses_real_reads_and_approval(client):
    unknown = post(client, 'agent/chat', {'message':'unknown message'})
    assert unknown['state'] == 'needs_clarification'
    read = post(client, 'agent/chat', {'message':'오늘 운동 루틴 목록을 보여 줘.'})
    assert read['state'] == 'read_result' and read['mode'] == 'synthetic'
    version = tool(client, 'list_routines')['version']
    change = post(client, 'agent/chat', {'message':'PULL B 하이로우를 첫 번째로 옮겨 줘.'})
    assert change['state'] == 'awaiting_approval' and version == tool(client, 'list_routines')['version']
    result = post(client, 'agent/confirm', {'proposal_token': change['result']['token']})
    assert result['version'] == version+1
