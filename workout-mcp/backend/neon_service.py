"""Workout tools backed exclusively by the hosted app's PostgreSQL (Neon) database."""

from .service import ROUTINES, Service, goal, today


class NeonWorkoutService(Service):
    mode = 'neon-demo'
    mixed_weights = True

    def __init__(self, store):
        super().__init__(None, None, draft_store=store)
        self.store = store

    def routine(self, routine):
        config = ROUTINES[routine]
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
        return self.store.prepare(self.normalize(payload))

    def commit(self, token):
        return self.store.commit(token)
