import os
import unittest
from datetime import date, timedelta
from unittest import mock
from uuid import uuid4

from backend.progress import analyze

START = date(2026, 10, 1)


def rec(week, weights, reps, *, bodyweight=False, unit='', day=0):
    """One session `week` weeks after START. `weights` is one number for every set or a list."""
    if not isinstance(weights, list):
        weights = [weights] * len(reps)
    record = {'reps': reps, 'weights': [None if w is None else str(w) for w in weights],
              'weight': None if len(set(weights)) > 1 or weights[0] is None else str(weights[0]),
              'unit': unit, 'bodyweight': bodyweight}
    return {'date': (START + timedelta(weeks=week, days=day)).isoformat(), 'record': record}


def status(records, sets=3, low=8, high=12, today=None):
    last = date.fromisoformat(records[-1]['date'])
    return analyze('종목', records, sets, low, high, today or last + timedelta(days=1), detail=True)


class ProgressStatusTest(unittest.TestCase):
    def test_reps_rising_at_the_same_weight(self):
        reps = [(10, 10, 10), (11, 10, 10), (10, 10, 10), (11, 11, 10), (11, 11, 11), (12, 11, 10)]
        result = status([rec(i, 30, list(r)) for i, r in enumerate(reps)])
        self.assertEqual((result['status']['code'], result['status']['label']), ('up', '수행 증가'))
        self.assertEqual(result['latest']['weights'], '30')
        self.assertEqual(result['spark'], [30, 31, 30, 32, 33, 33])

    def test_few_sessions_collect_a_baseline_and_show_the_change(self):
        result = status([rec(0, 30, [10, 10, 10]), rec(1, 30, [11, 10, 10])])
        self.assertEqual(result['status']['code'], 'collecting')
        self.assertEqual(result['latest']['delta'], 1)

    def test_extra_set_alone_is_not_progress(self):
        result = status([rec(0, 30, [10, 10, 10]), rec(1, 30, [10, 10, 10, 10])])
        self.assertEqual(result['latest']['delta'], 0)
        self.assertEqual([s['volume'] for s in result['sessions']], [900, 1200])

    def test_weight_increase_after_reaching_the_top(self):
        done = status([rec(0, 30, [12, 12, 12]), rec(1, 32.5, [8, 8, 8])])
        self.assertEqual((done['status']['code'], done['sessions'][1]['event']), ('weight_up', 'weight_up'))
        self.assertIsNone(done['latest']['delta'], 'reps at different weights are not compared')

        adapting = [rec(0, 30, [12, 12, 12]), rec(1, 32.5, [8, 7, 7])]
        self.assertEqual(status(adapting)['status']['code'], 'adapting')
        reached = status(adapting + [rec(2, 32.5, [8, 8, 8])])
        self.assertEqual((reached['status']['code'], reached['sessions'][2]['event']), ('weight_up', 'weight_up'))

    def test_heavier_weight_before_the_top_is_a_new_baseline(self):
        result = status([rec(0, 30, [10, 10, 9]), rec(1, 32.5, [8, 8, 8])])
        self.assertEqual((result['status']['code'], result['sessions'][1]['event']), ('collecting', 'new_config'))

    def test_decline_needs_six_sessions_and_two_low_ones(self):
        def build(totals):
            return [rec(i, 30, [t - 20, 10, 10]) for i, t in enumerate(totals)]
        self.assertEqual(status(build([30, 31, 30, 30, 27, 27]))['status']['code'], 'down')
        # One bad day is not a decline; four weeks without beating 31 is a stall candidate instead.
        self.assertEqual(status(build([30, 31, 30, 30, 30, 25]))['status']['code'], 'stall')
        self.assertNotEqual(status(build([30, 31, 27, 26]))['status']['code'], 'down')

    def test_stall_after_three_weeks_without_a_new_best(self):
        result = status([rec(i, 30, [r, 10, 10]) for i, r in enumerate([10, 10, 9, 10])])
        self.assertEqual(result['status']['code'], 'stall')

    def test_old_and_incomplete_latest_sessions(self):
        records = [rec(0, 30, [10, 10, 10]), rec(1, 30, [11, 10, 10])]
        stale = status(records, today=date.fromisoformat(records[-1]['date']) + timedelta(days=40))
        self.assertEqual(stale['status']['code'], 'stale')
        short = status(records + [rec(2, 30, [10, 10])])
        self.assertEqual((short['status']['code'], short['sessions'][-1]['excluded']), ('incomplete', '목표 세트 미완료'))
        self.assertEqual(short['spark'], [30, 31], 'the last comparable run stays visible')

    def test_mixed_weights_compare_in_set_order_and_mark_a_rep_pr(self):
        result = status([rec(0, [35, 30, 30], [9, 11, 10]), rec(1, [35, 30, 30], [10, 10, 10])])
        self.assertEqual((result['latest']['weights'], result['latest']['delta']), ('35 / 30 / 30', 0))
        self.assertEqual(result['latest']['pr'], '35 10회 · 같은 중량 반복 PR')
        changed = status([rec(0, [35, 30, 30], [12, 12, 12]), rec(1, [30, 35, 30], [10, 10, 10])])
        self.assertEqual(changed['sessions'][1]['event'], 'new_config')

    def test_bodyweight_and_unrecorded_weight(self):
        pullups = status([rec(i, 0, list(r), bodyweight=True) for i, r in enumerate([(9, 8, 7), (10, 8, 7)])])
        self.assertEqual((pullups['kind'], pullups['latest']['weights'], pullups['latest']['delta']), ('bodyweight', '맨몸', 1))
        self.assertEqual(pullups['latest']['pr'], '한 세트 10회 · 최고 반복 PR')
        self.assertIsNone(pullups['latest']['volume'])

        unknown = status([rec(i, None, [10 + i, 10, 10]) for i in range(4)])
        self.assertEqual((unknown['kind'], unknown['status']['label']), ('unweighted', '반복 증가 추정'))
        partial = status([rec(0, [30, None, 30], [12, 11, 10])])
        self.assertEqual(partial['status']['code'], 'incomplete')
        self.assertEqual(partial['status']['label'], '일부 중량 미기록')

    def test_pounds_match_the_same_kilograms(self):
        result = status([rec(0, 45.36, [10, 10, 10]), rec(1, 100, [11, 10, 10], unit='lb')])
        self.assertEqual(result['latest']['delta'], 1)

    def test_estimated_1rm_only_from_ten_reps_or_fewer(self):
        self.assertIsNone(status([rec(0, 30, [12, 12, 12])])['latest']['e1rm'])
        self.assertEqual(status([rec(0, 50, [10, 9, 8])])['latest']['e1rm'], 66.7)

    def test_no_records(self):
        result = analyze('종목', [], 3, 8, 12, START)
        self.assertEqual((result['status']['code'], result['latest'], result['spark']), ('none', None, []))


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class ProgressServiceTest(unittest.TestCase):
    def test_routine_cards_and_progress_views(self):
        from backend.neon_service import NeonWorkoutService
        from backend.postgres_store import PostgresWorkoutStore
        from psycopg.types.json import Jsonb

        store = PostgresWorkoutStore(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
        store.initialize()
        owner = uuid4().hex
        with store.connect() as connection:
            for item in [rec(i, 30, [10 + (i > 1), 10, 10], day=-60) for i in range(5)]:
                connection.execute(
                    'INSERT INTO workout_private_records (owner, workout_date, exercise, routine, memo, record) '
                    'VALUES (%s,%s,%s,%s,%s,%s)', (owner, item['date'], '티바로우', 'PULL A', '', Jsonb(item['record'])))
        today = (START + timedelta(weeks=4, days=-59)).isoformat()
        with mock.patch('backend.postgres_store.owner_key', return_value=owner), \
                mock.patch('backend.neon_service.today', return_value=today):
            service = NeonWorkoutService(store)
            card = {e['name']: e for e in service.routine('PULL A')['exercises']}
            self.assertEqual(card['티바로우']['progress']['spark'], [30, 30, 31, 31, 31])
            self.assertEqual(card['풀업']['progress']['status']['code'], 'none')
            overview = service.progress()
            self.assertIn('티바로우', overview['groups'][2]['exercises'])
            self.assertNotIn('sessions', overview['exercises']['티바로우'])
            detail = service.progress('티바로우')['exercise']
            self.assertEqual(len(detail['sessions']), 5)
        with store.connect() as connection:
            connection.execute('DELETE FROM workout_private_records WHERE owner=%s', (owner,))
