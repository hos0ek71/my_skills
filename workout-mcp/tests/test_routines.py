import asyncio
import copy
import os
import unittest
from unittest import mock
from uuid import uuid4

from mcp.shared.memory import create_connected_server_and_client_session

from backend import routines as rules
from backend.mcp_server import create_server
from backend.neon_service import NeonWorkoutService
from backend.workbook import Blocked

DEFAULT = rules.to_public(rules.default_internal())
KNOWN = ['풀업', '티바로우', '벤치프레스', '바벨 인클라인 벤치프레스', '체스트프레스', '케이블 로우', '풀다운 머신']


def ex(name, sets=3, low=8, high=12, rest=150):
    return {'name': name, 'sets': sets, 'reps_min': low, 'reps_max': high, 'rest_seconds': rest}


# An overhaul: PPL replaced by an upper/lower split, with one name typed differently from the history.
UPPER_LOWER = [
    {'id': 'UPPER A', 'label': '상체 A', 'body': '가슴 + 등', 'exercises': [ex('벤치 프레스'), ex('풀업', low=6), ex('티바로우')]},
    {'id': 'LOWER A', 'label': '하체 A', 'exercises': [ex('스쿼트', low=5, high=8, rest=180), ex('루마니안 데드리프트')]},
    {'id': 'REST', 'label': '휴식 · REST', 'body': '휴식', 'note': '가벼운 걷기', 'exercises': []},
]


class RoutineRulesTest(unittest.TestCase):
    def test_default_routines_are_valid_and_round_trip(self):
        self.assertEqual(rules.validate(copy.deepcopy(DEFAULT)), DEFAULT)
        self.assertEqual(rules.to_public(rules.to_internal(DEFAULT)), DEFAULT)

    def test_validation_fills_defaults_and_names_the_problem(self):
        [routine] = rules.validate([{'id': ' UPPER   A ', 'exercises': [ex('벤치프레스')]}])
        self.assertEqual((routine['id'], routine['label'], routine['body'], routine['note']), ('UPPER A',) * 3 + ('',))
        bad = [
            ([], '루틴 목록 전체'),
            ([{'id': 'A'}, {'id': 'A'}], 'A: 루틴 id가 중복'),
            ([{'id': 'A:B'}], '쌍점'),
            ([{'id': 'A', 'exercises': [ex('스쿼트'), ex('스쿼트')]}], 'A: 스쿼트 종목이 중복'),
            ([{'id': 'A', 'exercises': [ex('스쿼트', sets=6)]}], 'A 스쿼트 sets: 1~5'),
            ([{'id': 'A', 'exercises': [ex('스쿼트', low=12, high=8)]}], 'reps_min이 reps_max보다'),
            ([{'id': 'A', 'exercises': [{**ex('스쿼트'), 'sets': True}]}], '정수여야'),
            ([{'id': str(i)} for i in range(21)], '20개까지'),
        ]
        for routines, message in bad:
            with self.subTest(message=message), self.assertRaisesRegex(Blocked, message):
                rules.validate(routines)

    def test_overhaul_summary_warns_about_broken_history_links(self):
        summary = rules.summarize(DEFAULT, rules.validate(UPPER_LOWER), KNOWN)
        lines = '\n'.join(summary['lines'])
        self.assertIn('루틴 추가: UPPER A (상체 A) · 3종목: 벤치 프레스, 풀업, 티바로우', lines)
        self.assertIn('루틴 삭제: PUSH A', lines)
        self.assertIn('REST: 메모', lines)
        self.assertIn('벤치 프레스', summary['new_exercises_without_history'])
        self.assertTrue(any("'벤치프레스'" in w for w in summary['warnings']))
        self.assertIn('바벨 인클라인 벤치프레스', summary['dropped_exercises_with_history'])
        self.assertNotIn('풀업', summary['new_exercises_without_history'])

    def test_small_change_is_listed_per_exercise(self):
        new = copy.deepcopy(DEFAULT)
        push_a = new[0]['exercises']
        push_a[:] = [e for e in push_a if e['name'] != '체스트프레스'] + [ex('딥스', low=6)]
        push_a[0]['sets'] = 4
        lines = rules.summarize(DEFAULT, rules.validate(new), KNOWN)['lines']
        self.assertIn('PUSH A: 종목 삭제 · 체스트프레스', lines)
        self.assertIn('PUSH A: 종목 추가 · 딥스 3×6~12 · 휴식 2분 30초', lines)
        self.assertIn('PUSH A: 바벨 인클라인 벤치프레스 3×8~12 · 휴식 2분 30초 → 4×8~12 · 휴식 2분 30초', lines)


class RoutineToolsTest(unittest.TestCase):
    def test_routine_tools_are_visible_to_the_model(self):
        async def tools():
            async with create_connected_server_and_client_session(create_server(NeonWorkoutService(None))) as client:
                return {tool.name: tool for tool in (await client.list_tools()).tools}

        found = asyncio.run(tools())
        for name in ('list_routines', 'propose_routine_change', 'apply_routine_change'):
            self.assertNotIn('ui', found[name].meta or {}, name)
        self.assertTrue(found['list_routines'].annotations.readOnlyHint)
        self.assertTrue(found['apply_routine_change'].annotations.destructiveHint)
        self.assertEqual(found['get_routine'].meta['ui'], {'visibility': ['app']})
        self.assertNotIn('ui', found['get_progress'].meta or {}, 'the model can answer progress questions')
        self.assertTrue(found['get_progress'].annotations.readOnlyHint)


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class RoutineVersionsTest(unittest.TestCase):
    def test_routine_confirmation_is_bound_to_its_owner(self):
        from backend.postgres_store import PostgresWorkoutStore

        store = PostgresWorkoutStore(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
        store.initialize()
        service = NeonWorkoutService(store)
        owner_a, owner_b = uuid4().hex, uuid4().hex
        with mock.patch('backend.postgres_store.owner_key', return_value=owner_a):
            token = service.propose_routines(UPPER_LOWER)['token']
        with mock.patch('backend.postgres_store.owner_key', return_value=owner_b):
            with self.assertRaises(Blocked):
                service.apply_routines(token)
            self.assertEqual(service.list_routines()['version'], 0)
        with mock.patch('backend.postgres_store.owner_key', return_value=owner_a):
            self.assertEqual(service.apply_routines(token)['version'], 1)

    def test_overhaul_apply_and_restore(self):
        from backend.postgres_store import PostgresWorkoutStore

        store = PostgresWorkoutStore(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
        store.initialize()
        owner = uuid4().hex
        with mock.patch('backend.postgres_store.owner_key', return_value=owner):
            service = NeonWorkoutService(store)
            first = service.list_routines()
            self.assertEqual((first['version'], first['routines']), (0, DEFAULT))
            self.assertEqual([r['id'] for r in service.open()['routines']][:2], ['PUSH A', 'PUSH B'])

            proposal = service.propose_routines(UPPER_LOWER, note='상하체 분할로 변경')
            self.assertEqual(proposal['state'], 'proposed')
            self.assertEqual(service.list_routines()['version'], 0, 'a proposal changes nothing')

            applied = service.apply_routines(proposal['token'])
            self.assertEqual((applied['state'], applied['version']), ('applied', 1))
            self.assertTrue(service.apply_routines(proposal['token'])['already_applied'])
            self.assertEqual([r['id'] for r in service.open()['routines']], ['UPPER A', 'LOWER A', 'REST'])
            self.assertEqual([e['name'] for e in service.routine('UPPER A')['exercises']], ['벤치 프레스', '풀업', '티바로우'])
            with self.assertRaisesRegex(Blocked, '루틴을 찾을 수 없습니다: PUSH A'):
                service.routine('PUSH A')
            draft = {'date': '2026-11-29', 'routine': 'UPPER A', 'memo': '',
                     'records': [{'name': '풀업', 'sets': [{'weight': '0', 'reps': '8'}]}]}
            self.assertEqual(service.normalize(draft)['records'][0]['name'], '풀업')

            # A stale preview cannot overwrite a newer change.
            stale = service.propose_routines(DEFAULT)
            newer = service.propose_routines(UPPER_LOWER[:2] + [{**UPPER_LOWER[2], 'note': ''}])
            service.apply_routines(newer['token'])
            with self.assertRaisesRegex(Blocked, '미리보기 이후 루틴이 바뀌었습니다'):
                service.apply_routines(stale['token'])

            # Restore the original routines from version 0.
            original = service.list_routines(version=0)['routines']
            restored = service.apply_routines(service.propose_routines(original, note='원래대로')['token'])
            self.assertEqual(restored['version'], 3)
            self.assertEqual(service.list_routines()['routines'], DEFAULT)
            self.assertEqual(service.propose_routines(DEFAULT)['state'], 'unchanged')
            self.assertEqual([h['version'] for h in service.list_routines()['history']], [3, 2, 1, 0])
            with self.assertRaisesRegex(Blocked, '버전 9'):
                service.list_routines(version=9)
        from psycopg import sql

        with store.connect() as connection:
            for table in ('workout_private_routines', 'workout_private_routine_proposals'):
                connection.execute(sql.SQL('DELETE FROM {} WHERE owner=%s').format(sql.Identifier(table)), (owner,))
