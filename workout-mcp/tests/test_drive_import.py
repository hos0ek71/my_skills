import os
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from backend.demo import create
from backend.postgres_store import owner_for
from backend.workbook import Blocked, Workbook
from scripts.import_drive import apply, plan


def demo_workbook(extra_cells=()):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'demo.xlsm'
        create(path)
        raw = path.read_bytes()
    book = Workbook(raw)
    for cell, text in extra_cells:
        book.put(int(cell[1:]), cell[0], text)
    return book.pack()


class DriveImportPlanTest(unittest.TestCase):
    def test_table_rows_become_records_and_summary_rows_are_ignored(self):
        result = plan(demo_workbook())
        self.assertEqual(result['skipped'], [])
        [row] = result['rows']
        self.assertEqual((row['date'], row['exercise'], row['routine']), ('2026-11-22', '바벨 인클라인 벤치프레스', '가슴 + 삼두'))
        record = row['record']
        self.assertEqual((record['weight'], record['reps'], record['unit'], record['bodyweight']), ('40', [10, 9, 8], '', False))
        self.assertEqual((record['source'], record['source_cell']), ('drive-import', 'D2'))

    def test_free_text_weight_is_kept_and_unparsed_cells_are_reported(self):
        result = plan(demo_workbook([
            ('E2', '풀업 어시스트\n중량 가장 적은 무게\n1세트 · 10회'),
            ('F2', '딥스\n맨몸\n3세트 · 10 / 8 / 6회'),
            ('G2', '스트레칭\n가볍게'),
            ('H2', '케이블 컬\n중량 미기록\n2세트 · 12 / 11회'),
        ]))
        rows = {row['exercise']: row['record'] for row in result['rows']}
        self.assertEqual(rows['풀업 어시스트']['weight'], None)
        self.assertEqual(rows['풀업 어시스트']['note'], '중량 해석 실패: 중량 가장 적은 무게')
        self.assertTrue(rows['딥스']['bodyweight'])
        self.assertNotIn('note', rows['케이블 컬'])
        self.assertEqual([item['cell'] for item in result['skipped']], ['G2'])

    def test_same_exercise_twice_on_one_day_stops(self):
        with self.assertRaises(Blocked):
            plan(demo_workbook([('E2', '바벨 인클라인 벤치프레스\n중량 45\n1세트 · 5회')]))

    def test_owner_matches_hosted_app(self):
        self.assertEqual(owner_for('https://issuer.test', 'user_1'), owner_for('https://issuer.test', 'user_1'))
        self.assertNotEqual(owner_for('https://issuer.test', 'user_1'), owner_for('https://issuer.test', 'user_2'))


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class DriveImportApplyTest(unittest.TestCase):
    def test_apply_is_idempotent_and_refuses_conflicts(self):
        import psycopg

        from backend.postgres_store import PostgresWorkoutStore

        dsn = os.environ['WORKOUT_TEST_POSTGRES_DSN']
        PostgresWorkoutStore(dsn).initialize()
        owner = owner_for('https://issuer.test', uuid4().hex)
        rows = plan(demo_workbook())['rows']
        with psycopg.connect(dsn) as connection:
            self.assertEqual(apply(connection, rows, owner), (1, 0))
            self.assertEqual(apply(connection, rows, owner), (0, 1))
            changed = [{**rows[0], 'record': {**rows[0]['record'], 'weight': '45'}}]
            with self.assertRaises(Blocked):
                apply(connection, changed, owner)
            connection.execute('DELETE FROM workout_private_records WHERE owner=%s', (owner,))
