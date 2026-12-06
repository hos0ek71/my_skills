"""Protect the JSON types the workout editor reads before and after confirmation."""
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from test_web import ORIGIN, make_app


@pytest.mark.skipif(not os.environ.get('WORKOUT_TEST_POSTGRES_DSN'), reason='requires isolated test Postgres')
def test_editor_draft_and_confirmed_history_keep_distinct_wire_types(monkeypatch):
    day = '2026-11-26'
    monkeypatch.setattr('backend.neon_service.today', lambda: day)
    app = make_app(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
    headers = {'Authorization': f'Bearer web-{uuid4().hex}', 'Origin': ORIGIN}
    with TestClient(app, base_url=ORIGIN, headers=headers) as client:
        def tool(name, **arguments):
            response = client.post('/api/tool', json={'name': name, 'arguments': arguments})
            response.raise_for_status()
            return response.json()['structuredContent']

        def choice(routine):
            return next(row for row in tool('open_workout')['routines'] if row['id'] == routine)

        def squat():
            return next(row for row in tool('get_routine', routine='LEG')['exercises'] if row['name'] == '스쿼트')

        assert tool('get_routine', routine='REST')['exercises'] == []
        assert choice('LEG')['last_workout_status'] == 'no_history'
        assert choice('LEG')['last_workout_date'] is None
        assert squat()['history'] is None
        draft_id = f'v1:LEG:{day}'
        assert tool('get_draft', id=draft_id) == {'id': draft_id, 'revision': 0, 'data': None}

        sets = [{'weight': '40', 'reps': '9', 'unit': 'kg'},
                {'weight': '42.5', 'reps': '8', 'unit': 'kg'},
                {'weight': '42.5', 'reps': '7', 'unit': 'kg'}]
        draft = {'routine': 'LEG', 'date': day, 'memo': '', 'records': [{'name': '스쿼트', 'sets': sets}]}
        assert tool('save_draft', id=draft_id, revision=0, data=draft)['revision'] == 1
        assert tool('get_draft', id=draft_id) == {'id': draft_id, 'revision': 1, 'data': draft}

        prepared = tool('prepare_save', payload=draft)
        assert prepared['state'] == 'prepared'
        assert choice('LEG')['last_workout_status'] == 'no_history'
        assert tool('commit_save', token=prepared['token'])['state'] == 'verified'

        recorded = choice('LEG')
        assert (recorded['last_workout_status'], recorded['last_workout_date'],
                recorded['days_since_last_workout']) == ('recorded', day, 0)
        exercise = squat()
        history = exercise['history']
        assert (exercise['history_status'], history['date'], history['unit']) == ('verified', day, 'kg')
        assert history['weight'] is None  # A single display weight would misstate this mixed session.
        assert history['weights'] == ['40', '42.5', '42.5']
        assert history['reps'] == [9, 8, 7]
        assert [(s['weight'], s['reps']) for s in exercise['goal']] == [('40', '10'), ('42.5', '9'), ('42.5', '7')]
        assert tool('get_draft', id=draft_id)['data']['records'][0]['sets'] == sets
