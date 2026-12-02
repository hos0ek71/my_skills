"""Workout tools backed exclusively by the hosted app's PostgreSQL (Neon) database."""

from . import routines as routine_rules
from .service import Service, goal, today


class NeonWorkoutService(Service):
    mode = 'neon-demo'
    mixed_weights = True

    def __init__(self, store):
        super().__init__(None, None, draft_store=store)
        self.store = store

    def routine(self, routine):
        config = self.routine_config(routine)
        history = self.store.latest([name for name, *_ in config['exercises']])
        exercises = []
        for name, count, low, high, rest in config['exercises']:
            last = history.get(name)
            exercises.append({
                'name': name, 'count': count, 'low': low, 'high': high, 'rest': rest,
                'history': last, 'history_status': 'verified' if last else 'no_history',
                'goal': goal(last, count, low, high),
            })
        return {
            'routine': routine, 'label': config['label'], 'date': today(), 'source_verified': True,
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
