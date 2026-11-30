import os
import unittest
from unittest import mock
from uuid import uuid4

from backend.neon_service import NeonWorkoutService
from backend.service import goal
from backend.workbook import Blocked

# The draft that failed on 2026-11-28: the editor had switched off 풀업 set 1's bodyweight flag,
# and 티바로우 used a heavier first set.
PULL_A = {
    'date': '2026-11-28', 'routine': 'PULL A', 'memo': '',
    'records': [
        {'name': '풀업', 'sets': [
            {'weight': '0', 'reps': '10', 'unit': '', 'bodyweight': False},
            {'weight': '0', 'reps': '9', 'unit': '', 'bodyweight': True},
            {'weight': '0', 'reps': '9', 'unit': '', 'bodyweight': True}]},
        {'name': '티바로우', 'sets': [
            {'weight': '35', 'reps': '8', 'unit': ''},
            {'weight': '30', 'reps': '8', 'unit': ''},
            {'weight': '30', 'reps': '8', 'unit': ''}]},
    ],
}


class DefaultRoutines:
    """An account that has not changed its routines yet."""

    def current_routines(self):
        return 0, None


class NeonNormalizeTest(unittest.TestCase):
    def setUp(self):
        self.service = NeonWorkoutService(store=DefaultRoutines())

    def test_failed_draft_now_normalizes(self):
        pullup, tbar = self.service.normalize(PULL_A)['records']
        self.assertEqual((pullup['bodyweight'], pullup['weight'], pullup['weights']), (True, '0', ['0', '0', '0']))
        self.assertEqual((tbar['weight'], tbar['weights'], tbar['reps']), (None, ['35', '30', '30'], [8, 8, 8]))
        self.assertEqual(tbar['text'], '티바로우\n중량 35 / 30 / 30\n3세트 · 8 / 8 / 8회')

    def test_uniform_weight_keeps_single_weight(self):
        payload = {**PULL_A, 'records': [PULL_A['records'][1] | {'sets': [{'weight': '30', 'reps': '8'}] * 3}]}
        [tbar] = self.service.normalize(payload)['records']
        self.assertEqual((tbar['weight'], tbar['weights']), ('30', ['30', '30', '30']))

    def test_weighted_pullup_is_not_bodyweight(self):
        payload = {**PULL_A, 'records': [{'name': '풀업', 'sets': [{'weight': '5', 'reps': '8'}, {'weight': '0', 'reps': '8'}]}]}
        [pullup] = self.service.normalize(payload)['records']
        self.assertEqual((pullup['bodyweight'], pullup['weights']), (False, ['5', '0']))

    def test_error_names_exercise(self):
        payload = {**PULL_A, 'records': [{'name': '티바로우', 'sets': [{'weight': '30', 'reps': '0'}]}]}
        with self.assertRaisesRegex(Blocked, '^티바로우 1세트: 반복수'):
            self.service.normalize(payload)


class GoalTest(unittest.TestCase):
    def test_goal_uses_each_set_weight(self):
        last = {'weight': None, 'weights': ['35', '30', '30'], 'reps': [8, 8, 8], 'unit': '', 'bodyweight': False}
        self.assertEqual([g['weight'] for g in goal(last, 3, 8, 12)], ['35', '30', '30'])

    def test_goal_for_older_single_weight_record(self):
        last = {'weight': '30', 'reps': [12, 12, 12], 'unit': '', 'bodyweight': False}
        self.assertEqual([(g['weight'], g['reps']) for g in goal(last, 3, 8, 12)], [('30', '12')] * 3)

    def test_unknown_weight_gives_blank_goal(self):
        last = {'weight': None, 'reps': [10], 'unit': '', 'bodyweight': False}
        self.assertEqual(goal(last, 1, 8, 12)[0]['weight'], '')


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class NeonSaveTest(unittest.TestCase):
    def test_mixed_weights_save_and_come_back_as_history(self):
        from backend.postgres_store import PostgresWorkoutStore

        store = PostgresWorkoutStore(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
        store.initialize()
        owner = uuid4().hex
        with mock.patch('backend.postgres_store.owner_key', return_value=owner):
            service = NeonWorkoutService(store)
            prepared = service.prepare(PULL_A)
            self.assertEqual(prepared['state'], 'prepared')
            self.assertEqual(service.commit(prepared['token'])['message'], '운동 기록을 저장했습니다.')
            self.assertEqual(service.prepare(PULL_A)['state'], 'duplicate')

            routine = {item['name']: item for item in service.routine('PULL A')['exercises']}
            self.assertEqual(routine['티바로우']['history']['weights'], ['35', '30', '30'])
            self.assertEqual([g['weight'] for g in routine['티바로우']['goal']], ['35', '30', '30'])
            self.assertTrue(routine['풀업']['history']['bodyweight'])

            changed = {**PULL_A, 'records': [PULL_A['records'][1] | {'sets': [{'weight': '40', 'reps': '8'}]}]}
            with self.assertRaisesRegex(Blocked, '^티바로우: 이 날짜에 다른 값으로'):
                service.prepare(changed)
        from psycopg import sql

        with store.connect() as connection:
            for table in ('workout_private_records', 'workout_private_confirmations'):
                connection.execute(sql.SQL('DELETE FROM {} WHERE owner=%s').format(sql.Identifier(table)), (owner,))
