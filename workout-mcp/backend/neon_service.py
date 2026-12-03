"""Workout tools backed exclusively by the hosted app's PostgreSQL (Neon) database."""

from datetime import date

from . import progress as progress_rules
from . import routines as routine_rules
from .postgres_store import LastWorkoutLookupFailed
from .service import Blocked, Service, goal, today


class NeonWorkoutService(Service):
    mode = 'neon-demo'
    mixed_weights = True

    def __init__(self, store):
        super().__init__(None, None, draft_store=store)
        self.store = store

    def open(self, routine=None):
        day = date.fromisoformat(today())
        configs = self.routines()
        workout_ids = [rid for rid, config in configs.items() if config['exercises']]
        dates = {}
        lookup_failed = False
        if workout_ids:
            try:
                dates = self.store.last_workout_dates(workout_ids, day)
            except LastWorkoutLookupFailed:
                lookup_failed = True

        routines = []
        for rid, config in configs.items():
            last = dates.get(rid)
            if not config['exercises']:
                status = 'rest'
            elif lookup_failed:
                status = 'lookup_failed'
            elif last is not None:
                status = 'recorded'
            else:
                status = 'no_history'
            routines.append({
                'id': rid, 'label': config['label'], 'last_workout_status': status,
                'last_workout_date': last.isoformat() if last is not None else None,
                'days_since_last_workout': (day - last).days if last is not None else None,
            })
        return {'mode': self.mode, 'date': day.isoformat(), 'routines': routines, 'requested': routine}

    def routine(self, routine):
        config = self.routine_config(routine)
        history = self.store.history([name for name, *_ in config['exercises']])
        day = today()
        exercises = []
        for name, count, low, high, rest in config['exercises']:
            records = history.get(name, [])
            last = {**records[-1]['record'], 'date': records[-1]['date']} if records else None
            exercises.append({
                'name': name, 'count': count, 'low': low, 'high': high, 'rest': rest,
                'history': last, 'history_status': 'verified' if last else 'no_history',
                'goal': goal(last, count, low, high),
                'progress': progress_rules.analyze(name, records, count, low, high, day),
            })
        return {
            'routine': routine, 'label': config['label'], 'date': day, 'source_verified': True,
            'note': config.get('note', ''), 'exercises': exercises,
        }

    def prepare(self, payload):
        version, _ = self.store.current_routines()
        return self.store.prepare(self.normalize(payload), version)

    def commit(self, token):
        return self.store.commit(token)

    # Routines are stored per account; until the first change they are the file defaults (version 0).
    def routines(self):
        _, public = self.store.current_routines()
        return routine_rules.to_internal(public) if public is not None else routine_rules.default_internal()

    def list_routines(self, version=None):
        current_version, public = self.store.current_routines()
        if version is None or version == current_version:
            version, chosen = current_version, public
        elif version == 0:
            chosen = None
        else:
            chosen = self.store.routine_version(version)
        if chosen is None:
            chosen = routine_rules.to_public(routine_rules.default_internal())
        return {
            'version': version, 'current_version': current_version, 'routines': chosen,
            'known_exercises': self.store.exercise_names(), 'history': self.store.routine_history(),
            'limits': routine_rules.LIMITS,
        }

    def propose_routines(self, routines, note=''):
        new = routine_rules.validate(routines)
        note = ' '.join(str(note or '').split())[:200]
        current_version, public = self.store.current_routines()
        old = public if public is not None else routine_rules.to_public(routine_rules.default_internal())
        summary = routine_rules.summarize(old, new, self.store.exercise_names())
        if old == new:
            return {'state': 'unchanged', 'message': '지금 루틴과 같습니다.', 'version': current_version}
        token = self.store.propose_routines(current_version, new, note, summary)
        return {'state': 'proposed', 'token': token, 'base_version': current_version, 'note': note,
                'routines': new, **summary,
                'message': '아직 적용되지 않았습니다. 변경 내용을 사용자에게 보여 주고 확인을 받은 뒤 apply_routine_change를 호출하세요.'}

    def apply_routines(self, token):
        return self.store.apply_routines(token)

    def progress(self, exercise=None):
        routines = self.routines()
        targets = {}
        for config in routines.values():
            for name, count, low, high, _ in config['exercises']:
                targets.setdefault(name, (count, low, high))
        day = today()
        if exercise is not None:
            if exercise not in targets:
                raise Blocked(f'현재 루틴에 없는 종목입니다: {exercise}')
            records = self.store.history([exercise]).get(exercise, [])
            return {'date': day, 'exercise': progress_rules.analyze(exercise, records, *targets[exercise], day, detail=True)}
        history = self.store.history(list(targets))
        return {
            'date': day,
            'basis': '같은 중량에서 목표 세트 총 반복수',
            'groups': [{'routine': rid, 'label': config['label'], 'exercises': [n for n, *_ in config['exercises']]}
                       for rid, config in routines.items() if config['exercises']],
            'exercises': {name: progress_rules.analyze(name, history.get(name, []), *target, day)
                          for name, target in targets.items()},
        }
