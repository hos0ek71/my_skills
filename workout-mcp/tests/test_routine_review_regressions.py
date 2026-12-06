"""Regression cases from the independent routine review audits."""
import os
from datetime import date, timedelta

import pytest

from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore, owner_key
from backend.routine_review_service import ReviewError, RoutineReviewService
from backend.service import today
from test_routine_review_selection import account


@pytest.fixture
def workout():
    if not os.getenv('WORKOUT_TEST_POSTGRES_DSN'):
        pytest.skip('requires isolated PostgreSQL')
    store = PostgresWorkoutStore(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
    store.initialize()
    with account():
        svc = NeonWorkoutService(store)
        review = RoutineReviewService(svc)
        review.initialize()
        yield svc, review


def record(service, age, n, name='벤치프레스', unit='kg'):
    day = date.fromisoformat(today()) - timedelta(days=age)
    sets = [{'weight':'50', 'unit':unit, 'reps':str(n)} for _ in range(3)]
    prepared = service.prepare({'date':day.isoformat(), 'routine':'PUSH B', 'records':[{'name':name, 'sets':sets}]})
    assert service.commit(prepared['token'])['state'] == 'verified'


def analyze(review, goal='hypertrophy', priority='chest', plan=None):
    return review.analyze('PUSH B', {'goal':goal, 'priority':priority, 'weekly_plan':['PUSH B'] if plan is None else plan})


def axis(report, key):
    return next(a for a in report['axes'] if a['axis'] == key)


def test_same_progress_when_unchanged_exercise_history_spans_eight_week_boundary(workout):
    svc, review = workout
    for days, reps in zip([64,54,48,41,34,27], [12,12,12,9,9,8]):
        record(svc, days, reps)
    report = analyze(review, 'strength', 'balanced')
    track, = axis(report, 'progression')['metrics']['series']
    assert svc.progress('벤치프레스')['exercise']['status']['code'] == 'down'
    assert track['status'] == 'down'


def test_sample_count_covers_the_sessions_used_for_the_declared_medians(workout):
    svc, review = workout
    for days, reps in zip([62,55,48,40,32,20], [12,12,12,9,9,8]):
        record(svc, days, reps)
    track, = axis(analyze(review), 'progression')['metrics']['series']
    assert track['detail'] == '최근 3회 중앙값 27회 · 그 전 3회 36회'
    assert track['comparable_samples'] == 6


def test_weekly_priority_coverage_accounts_for_scheduled_routines(workout):
    svc, review = workout
    for age in [25,18,11,4]:
        record(svc, age, 10)
    press = analyze(review, priority='back', plan=['PUSH B'])
    press_pull = analyze(review, priority='back', plan=['PUSH B','PULL A'])
    back = [axis(rep,'volume')['metrics']['planned_weekly']['direct_sets']['back'] for rep in [press,press_pull]]
    assert back == [0,9]
    assert axis(press,'composition') != axis(press_pull,'composition')


def test_identical_preview_retry_after_workout_save_recovers_valid_preview(workout):
    svc, review = workout
    report = analyze(review)
    selected = [next(c['id'] for c in report['candidates'] if c['kind']=='position')]
    original = review.preview(report['analysis_id'], selected, 0)
    record(svc, 0, 9, 'OHP')
    replay = review.preview(report['analysis_id'], selected, 0)
    assert original == replay
    with svc.store.connect() as conn:
        proposals = conn.execute('SELECT token, applied_version FROM workout_private_routine_proposals WHERE owner=%s',
                                 (owner_key(),)).fetchall()
    assert proposals == [(original['result']['token'], None)]
    assert svc.store.current_routines()[0] == 0


def test_cancel_of_first_selection_never_reports_second_selection_as_its_own(workout):
    svc, review = workout
    for age in [19,15,11,7,3,1]:
        record(svc, age, 12)
    report = analyze(review)
    ids = {c['kind']: c['id'] for c in report['candidates']}
    aid = report['analysis_id']
    review.preview(aid, [ids['position']], 0)
    assert review.cancel(aid, 1)['state']=='cancelled'
    second = review.preview(aid, [ids['reps']], 2)
    svc.confirm_agent_proposal(second['result']['token'], active_sources={'review'})
    try:
        res = review.cancel(aid, 1)
    except ReviewError as error:
        assert error.code == 'review_selection_conflict'
    else:
        assert res['state'] == 'cancelled'
    assert svc.store.current_routines()[0] == 1
    repeated = svc.confirm_agent_proposal(second['result']['token'], active_sources={'review'})
    assert repeated['already_applied'] and repeated['version'] == 1


def test_older_comparison_record_invalidates_new_preview(workout):
    service, review = workout
    report = analyze(review)
    option = next(c for c in report['candidates'] if c['kind'] == 'position')
    record(service, 64, 12)
    with pytest.raises(ReviewError, match='stale_review'):
        review.preview(report['analysis_id'], [option['id']], 0)
