"""Synthetic local records and the existing public test corpus for the chat planner."""
import json
from datetime import date, timedelta
from pathlib import Path

from psycopg.types.json import Jsonb

from backend.equipment_grouping import high_row_preset
from backend.postgres_store import owner_key
from backend.service import today


class FixturePlanner:
    def __init__(self):
        directory = Path(__file__).resolve().parents[2] / 'docs/tasks/evidence/wo-agent-01'
        self.plans = {message: calls for file in ('cases.json', 'holdout.json')
                      for _, _, message, calls in json.loads((directory / file).read_text(encoding='utf-8'))}

    async def infer(self, message, timeout):
        tools = [{'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}
                 for name, args in self.plans[message]]
        return {'choices': [{'finish_reason': 'tool_calls' if tools else 'stop',
                             'message': {'content': None, 'tool_calls': tools}}]}


def seed(service):
    routines = service.list_routines()['routines']
    preset = high_row_preset()
    pull = next(routine for routine in routines if routine['id'] == preset['routine'])
    high_row = next(exercise for exercise in pull['exercises'] if exercise['name'] == preset['name'])
    high_row.update({k: v for k, v in preset.items() if k != 'routine'})
    proposal = service.propose_routines(routines, '합성 기구 이력')
    service.apply_routines(proposal['token'])
    # Exercise the existing save/confirmation contract for dated training history.
    for i, days in enumerate((16, 12, 8, 4)):
        day = (date.fromisoformat(today()) - timedelta(days=days)).isoformat()
        for routine, exercise, weight in [('PUSH A', '바벨 인클라인 벤치프레스', 35),
                                          ('PUSH B', '벤치프레스', 45),
                                          ('PULL A', '풀업', 0)]:
            payload = {'routine': routine, 'date': day, 'records': [
                {'name': exercise, 'sets': [{'weight': str(weight), 'unit': 'kg', 'reps': str(8+i)}] * 3}]}
            service.commit(service.prepare(payload)['token'])
        with service.store.connect() as connection:
            for option, weight in zip(preset['equipment_options'], (36, 22), strict=True):
                record = {'name': high_row['name'], 'weights': [str(weight)] * 3,
                          'weight': str(weight), 'unit': 'kg', 'reps': [8+i] * 3,
                          'text': f'{weight} kg × {8+i}', 'equipment_label': option['label'], 'bodyweight': False}
                connection.execute('INSERT INTO workout_private_equipment_records '
                                   '(owner, workout_date, routine, slot_id, equipment_id, memo, record) '
                                   'VALUES (%s,%s,%s,%s,%s,%s,%s)',
                                   (owner_key(), day, pull['id'], high_row['slot_id'], option['id'], '', Jsonb(record)))
