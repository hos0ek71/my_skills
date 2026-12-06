"""Account-scoped report, subset preview and ordinary confirm in isolated PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import copy_context
from copy import deepcopy
from datetime import date, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from psycopg.types.json import Jsonb

from backend import routines
from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore, owner_key
from backend.routine_review_service import ReviewError, RoutineReviewService
from backend.service import today
from backend.workbook import Blocked


@pytest.fixture
def store():
    dsn = os.getenv('WORKOUT_TEST_POSTGRES_DSN')
    if not dsn:
        pytest.skip('requires isolated test Postgres')
    store = PostgresWorkoutStore(dsn)
    store.initialize()
    with account():
        yield store


@contextmanager
def account():
    token = AccessToken(token='synthetic', client_id='synthetic', scopes=[], subject=uuid4().hex,
                        claims={'iss': 'https://synthetic.invalid'})
    previous = auth_context_var.set(AuthenticatedUser(token))
    try:
        yield
    finally:
        auth_context_var.reset(previous)


PROFILE = {'goal': 'hypertrophy', 'priority': 'chest', 'weekly_plan': ['PUSH B']}
ROUTINE = 'PUSH B'


def candidates(snapshot, profile):
    assert profile == PROFILE
    assert snapshot['routine'] == ROUTINE
    choices = [('move', '벤치프레스', 'position', 2, 1),
               ('rest', 'OHP', 'rest_seconds', 150, 180),
               ('sets', 'OHP', 'sets', 3, 4),
               ('reps', 'OHP', 'reps', [6, 12], [7, 12])]
    return {'axes': [], 'source': 'local', 'keep': [], 'uncertain': [], 'candidates': [
        {'id': key, 'exercise': name, 'kind': kind, 'before': before, 'after': after,
         'reason': '합성 사례', 'evidence_ids': ['sample']} for key, name, kind, before, after in choices
    ]}


@pytest.fixture
def review(store):
    with account():
        service = RoutineReviewService(NeonWorkoutService(store), analyzer=candidates)
        service.initialize()
        yield service


def candidate_ids(report):
    return {c['kind']: c['id'] for c in report['candidates']}


def version_and_routine(store):
    version, public = store.current_routines()
    public = public if public is not None else routines.to_public(routines.default_internal())
    return version, next(r for r in public if r['id'] == ROUTINE)


def add_record(store, *, target='OHP', days=1):
    day = date.fromisoformat(today()) - timedelta(days=days)
    with store.connect() as connection:
        connection.execute(
            'INSERT INTO workout_private_records (owner, workout_date, exercise, routine, memo, record) '
            'VALUES (%s,%s,%s,%s,%s,%s)', (owner_key(), day, target, ROUTINE, 'private memo',
                                            Jsonb({'name': target, 'reps': [8, 9], 'weights': [20, 20],
                                                   'unit': 'kg', 'text': 'private original'})))


def test_only_selected_effects_are_previewed(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    aid = report['analysis_id']
    ids = candidate_ids(report)
    assert report['base_version'] == report['selection_revision'] == 0
    empty = review.preview(aid, [], 0)
    assert empty['state'] == 'unchanged' and 'token' not in empty['result']
    v, selected = version_and_routine(store)
    original = deepcopy(selected)
    picked = review.preview(aid, [ids['position'], ids['sets']], empty['selection_revision'])
    preview = picked['result']
    assert any('벤치프레스' in line and 'OHP' in line for line in preview['lines'])
    assert version_and_routine(store) == (v, original)
    assert review.preview(aid, [ids['sets'], ids['position']], empty['selection_revision']) == picked
    with pytest.raises(Blocked):
        NeonWorkoutService(store).apply_routines(preview['token'])
    with account(), pytest.raises(Blocked):
        NeonWorkoutService(store).confirm_agent_proposal(preview['token'], active_sources={'review'})
    confirmed = NeonWorkoutService(store).confirm_agent_proposal(preview['token'], active_sources={'review'})
    assert confirmed['version'] == 1
    assert NeonWorkoutService(store).confirm_agent_proposal(preview['token'], active_sources={'review'})['already_applied']
    original['exercises'].insert(0, original['exercises'].pop(1))
    original['exercises'][1]['sets'] = 4
    assert version_and_routine(store) == (1, original)


def test_reselection_cancels_only_prior_token_and_retries_are_idempotent(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    aid, ids = report['analysis_id'], candidate_ids(report)
    first = review.preview(aid, [ids['position']], 0)
    with pytest.raises(ReviewError) as conflict:
        review.preview(aid, [ids['rest_seconds']], 0)
    assert conflict.value.status == 409
    released = review.cancel(aid, first['selection_revision'])
    assert review.cancel(aid, first['selection_revision']) == released
    with pytest.raises(Blocked):
        NeonWorkoutService(store).confirm_agent_proposal(first['result']['token'], active_sources={'review'})
    second = review.preview(aid, [ids['rest_seconds'], ids['reps']], released['selection_revision'])
    assert second['result']['token'] != first['result']['token']
    NeonWorkoutService(store).confirm_agent_proposal(second['result']['token'], active_sources={'review'})
    assert review.cancel(aid, second['selection_revision'])['state'] == 'applied'
    exercise = version_and_routine(store)[1]['exercises'][0]
    assert [exercise[k] for k in ('name', 'sets', 'reps_min', 'reps_max', 'rest_seconds')] == [
        'OHP', 3, 7, 12, 180]


def test_foreign_stale_expired_and_unknown_choices_issue_no_token(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    aid, ids = report['analysis_id'], candidate_ids(report)
    with account(), pytest.raises(ReviewError) as foreign:
        review.preview(aid, [ids['rest_seconds']], 0)
    assert foreign.value.status == 404
    with pytest.raises(ReviewError):
        review.preview(aid, ['remote-forged'], 0)
    add_record(store)
    with pytest.raises(ReviewError) as stale:
        review.preview(aid, [ids['rest_seconds']], 0)
    assert stale.value.status == 409
    other = review.analyze(ROUTINE, PROFILE)['analysis_id']
    with store.connect() as connection:
        connection.execute("UPDATE workout_private_routine_reviews SET expires_at=now()-interval '1 second' "
                           "WHERE owner=%s AND id=%s", (owner_key(), other))
    with pytest.raises(ReviewError) as expired:
        review.preview(other, ['move'], 0)
    assert expired.value.status in (404, 409)
    with store.connect() as connection:
        assert connection.execute('SELECT count(*) FROM workout_private_routine_proposals WHERE owner=%s',
                                  (owner_key(),)).fetchone() == (0,)


def test_analysis_snapshot_limits_account_period_and_record_fields(store):
    add_record(store)
    add_record(store, target='old', days=100)
    with account():
        add_record(store, target='foreign')
    def inspect(snapshot, profile):
        assert len(snapshot['records']) == 1
        row = snapshot['records'][0]
        assert (row['routine'], row['exercise'], row['record']['reps']) == (ROUTINE, 'OHP', [8, 9])
        assert 'memo' not in row and 'text' not in row['record']
        return candidates(snapshot, profile)
    check = RoutineReviewService(NeonWorkoutService(store), analyzer=inspect)
    check.initialize()
    assert check.analyze(ROUTINE, PROFILE)['base_version'] == 0


def test_approval_racing_cancel_has_only_one_effect(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    aid, ids = report['analysis_id'], candidate_ids(report)
    preview = review.preview(aid, [ids['rest_seconds']], 0)
    barrier = Barrier(2)
    def run(operation):
        barrier.wait(timeout=5)
        try:
            return operation()
        except Blocked:
            return None
    with ThreadPoolExecutor(2) as pool:
        approve = pool.submit(copy_context().run, run, lambda: NeonWorkoutService(store).confirm_agent_proposal(
            preview['result']['token'], active_sources={'review'}))
        cancel = pool.submit(copy_context().run, run, lambda: review.cancel(aid, preview['selection_revision']))
        applied, stopped = approve.result(timeout=10), cancel.result(timeout=10)
    assert (applied is None, stopped['state'], version_and_routine(store)[0]) in {
        (True, 'cancelled', 0), (False, 'applied', 1)}


def test_report_ids_do_not_select_candidates_from_another_analysis(review):
    first = review.analyze(ROUTINE, PROFILE)
    second = review.analyze(ROUTINE, PROFILE)
    with pytest.raises(ReviewError) as fault:
        review.preview(second['analysis_id'], [first['candidates'][0]['id']], 0)
    assert fault.value.code == 'invalid_review_selection'


def test_bad_combo_and_extraneous_normalization_roll_back_token(store, monkeypatch):
    def options(snapshot, profile):
        report = candidates(snapshot, profile)
        duplicate = {**report['candidates'][2], 'id': 'alternative', 'after': 5}
        dependent = {**report['candidates'][1], 'id': 'dependent', 'requires': ['sets']}
        report['candidates'].extend([duplicate, dependent])
        return report
    review = RoutineReviewService(NeonWorkoutService(store), analyzer=options)
    review.initialize()
    report = review.analyze(ROUTINE, PROFILE)
    aid = report['analysis_id']
    choices = report['candidates']
    for subset in ([choices[2]['id'], choices[4]['id']], [choices[5]['id']]):
        with pytest.raises(ReviewError) as invalid:
            review.preview(aid, subset, 0)
        assert invalid.value.code == 'review_selection_conflict'

    # A grouping pass that unexpectedly changes an unselected field must not leave a usable token.
    from backend import equipment_grouping
    original = equipment_grouping.group
    def unexpected(proposed, old, history):
        result, lines = original(proposed, old, history)
        result[0]['label'] += ' synthetic'
        return result, lines
    monkeypatch.setattr(equipment_grouping, 'group', unexpected)
    with pytest.raises(ReviewError) as changed:
        review.preview(aid, [choices[2]['id']], 0)
    assert changed.value.code == 'unexpected_review_change'
    with store.connect() as conn:
        assert conn.execute('SELECT count(*) FROM workout_private_routine_proposals WHERE owner=%s',
                            (owner_key(),)).fetchone() == (0,)


def test_routine_revision_and_request_deadline(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    with pytest.raises(ReviewError) as timed:
        review.preview(report['analysis_id'], [candidate_ids(report)['sets']], 0, deadline=0)
    assert (timed.value.status, timed.value.code) == (504, 'review_timeout')
    regular = NeonWorkoutService(store)
    old = regular.list_routines()['routines']
    old[0]['label'] += ' synthetic'
    regular.apply_routines(regular.propose_routines(old)['token'])
    with pytest.raises(ReviewError) as stale:
        review.preview(report['analysis_id'], [candidate_ids(report)['rest_seconds']], 0)
    assert stale.value.code == 'stale_review'


def test_local_analysis_and_existing_confirmation_change_only_the_selected_order(store):
    service = RoutineReviewService(NeonWorkoutService(store))
    service.initialize()
    report = service.analyze(ROUTINE, PROFILE)
    assert report['source'] == 'local' and len(report['axes']) == 6
    option = next(c for c in report['candidates'] if c['kind'] == 'position')
    before = version_and_routine(store)[1]['exercises']
    proposed = service.preview(report['analysis_id'], [option['id']], report['selection_revision'])
    NeonWorkoutService(store).confirm_agent_proposal(proposed['result']['token'], active_sources={'review'})
    after = version_and_routine(store)[1]['exercises']
    assert after[0]['name'] == option['exercise']
    assert {e['name']: e for e in after} == {e['name']: e for e in before}


def test_known_rest_day_and_distinct_performed_records(store):
    day = today()
    # A pre-migration row can have the same explicit identity as the modern record.
    # An unspecified row and different equipment options on that date remain independent.
    evidence = {'name': '하이로우', 'reps': [8, 8], 'weights': [30, 30], 'unit': 'kg'}
    with store.connect() as db:
        owner = owner_key()
        for name, record in [('하이로우', evidence),
                             ('explicit historical alias', {**evidence, 'slot_id': 'high-row', 'equipment_id': 'life'})]:
            db.execute('INSERT INTO workout_private_records (owner, workout_date, exercise, routine, memo, record) '
                       'VALUES (%s,%s,%s,%s,%s,%s)', (owner, day, name, ROUTINE, '', Jsonb(record)))
        for option in ('life', 'nautilus'):
            db.execute('INSERT INTO workout_private_equipment_records '
                       '(owner,workout_date,slot_id,equipment_id,routine,memo,record) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                       (owner, day, 'high-row', option, ROUTINE, '', Jsonb(evidence)))

    def inspect(snapshot, profile):
        assert profile['weekly_plan'] == [ROUTINE, 'REST']
        assert {(r['exercise'], r.get('equipment_id')) for r in snapshot['records']} == {
            ('하이로우', None), ('하이로우', 'life'), ('하이로우', 'nautilus')}
        assert len(snapshot['records']) == 3
        return candidates(snapshot, PROFILE)
    review = RoutineReviewService(NeonWorkoutService(store), analyzer=inspect)
    review.initialize()
    assert review.analyze(ROUTINE, {**PROFILE, 'weekly_plan': [ROUTINE, 'REST']})['base_version'] == 0
    with pytest.raises(ReviewError):
        review.analyze('REST', PROFILE)


def test_concurrent_identical_preview_and_expired_token_recovery(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    aid, choices = report['analysis_id'], [candidate_ids(report)['sets']]
    start = Barrier(2)
    def send():
        start.wait(timeout=5)
        return review.preview(aid, choices, 0)
    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(copy_context().run, send) for _ in range(2)]
        first, second = [f.result(timeout=10) for f in calls]
    assert first == second
    with store.connect() as conn:
        rows = conn.execute("UPDATE workout_private_routine_proposals SET created_at=now()-interval '16 minutes' "
                            "WHERE owner=%s RETURNING token", (owner_key(),)).fetchall()
    assert rows == [(first['result']['token'],)]
    with pytest.raises(ReviewError):
        review.preview(aid, choices, 0)
    assert store.current_routines()[0] == 0


def test_preview_retry_rejects_changed_routine_version(review, store):
    report = review.analyze(ROUTINE, PROFILE)
    aid, choices = report['analysis_id'], [candidate_ids(report)['sets']]
    review.preview(aid, choices, 0)
    svc = NeonWorkoutService(store)
    public = svc.list_routines()['routines']
    public[0]['label'] += ' synthetic'
    svc.apply_routines(svc.propose_routines(public)['token'])
    with pytest.raises(ReviewError):
        review.preview(aid, choices, 0)
    assert store.current_routines()[0] == 1


@pytest.mark.parametrize('applied', [False, True])
def test_legacy_selection_replay_preserves_only_committed_result(review, store, applied):
    report = review.analyze(ROUTINE, PROFILE)
    aid, ids = report['analysis_id'], [candidate_ids(report)['sets']]
    preview = review.preview(aid, ids, 0)
    token = preview['result']['token']
    if applied:
        NeonWorkoutService(store).confirm_agent_proposal(token, active_sources={'review'})
    with store.connect() as conn:
        conn.execute("UPDATE workout_private_routine_proposals SET summary=summary-'_agent_source' "
                     "WHERE owner=%s AND token=%s", (owner_key(), token))
    if applied:
        result = review.cancel(aid, preview['selection_revision'])
        assert result['state'] == 'applied' and result['version'] == 1
    else:
        with pytest.raises(ReviewError):
            review.preview(aid, ids, 0)
    assert store.current_routines()[0] == int(applied)
