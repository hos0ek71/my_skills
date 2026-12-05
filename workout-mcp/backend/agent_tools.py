"""Agent tool execution within the existing Workout account and proposal boundaries."""

from copy import deepcopy
from time import monotonic

from . import equipment, equipment_grouping, routines
from .postgres_store import StaleAgentRoutine
from .workbook import Blocked


CHANGE = 'propose_routine_change'
TARGET_KEYS = {'sets': 'sets', 'rep_min': 'reps_min', 'rep_max': 'reps_max', 'rest_seconds': 'rest_seconds'}
BRAND_IDS = {machine.local: machine.id for machine in equipment_grouping.MACHINES.values()}


class ClarificationNeeded(Exception):
    """The request does not resolve to exactly one permitted target."""


def remaining(deadline):
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _exercise_matches(exercises, name):
    return [item for item in exercises if name in (item['name'], item.get('legacy_name'))]


def _one(items):
    if len(items) != 1:
        raise ClarificationNeeded
    return items[0]


class ToolExecutor:
    def __init__(self, service):
        self.service = service

    def version(self):
        return self.service.store.current_routines()[0]

    def execute(self, calls, version, deadline):
        remaining(deadline)
        if calls[0][0] == CHANGE:
            result = self._propose(calls[0][1], version, deadline)
            if result['state'] == 'error':
                raise ClarificationNeeded
            return {'state': 'awaiting_approval' if result['state'] == 'proposed' else 'unchanged',
                    'result': {key: result[key] for key in ('token', 'base_version', 'version', 'lines', 'warnings')
                               if key in result}}
        configured = (self.service.store.current_routines()[1] or []) if len(calls) == 2 else None
        reads = [self._prepare_read(name, args, configured) for name, args in calls]
        results = []
        for read, arguments in reads:
            remaining(deadline)
            results.append(read(**arguments))
        return {'state': 'read_result', 'result': results[0] if len(results) == 1 else results}

    def _prepare_read(self, name, args, configured):
        readers = {
            'open_workout': self.service.open, 'list_routines': self.service.list_routines,
            'get_routine': self.service.routine, 'get_progress': self.service.progress,
        }
        if name != 'get_progress' or 'equipment' not in args:
            return readers[name], args
        brand = BRAND_IDS[args['equipment']]
        if configured is None:
            configured = self.service.store.current_routines()[1] or []
        slots = []
        for routine in configured:
            for exercise in _exercise_matches(routine['exercises'], args['exercise']):
                for option in exercise.get('equipment_options', []):
                    label = equipment_grouping.LABELS.get(equipment_grouping.key(option['label']))
                    if option['id'] == brand or (label and label.id == brand):
                        slots.append((exercise['slot_id'], option['id']))
        slot_id, option_id = _one(slots)
        return self.service.progress, {'slot_id': slot_id, 'equipment_id': option_id}

    def _propose(self, args, version, deadline):
        current, public = self.service.store.current_routines()
        if current != version:
            raise StaleAgentRoutine
        action = args['action']
        if action == 'restore_previous':
            if current is None or current <= 0:
                raise ClarificationNeeded
            # Versions are dense, and list_routines emits the existing restore contract.
            proposal = self.service.list_routines(version=current - 1).get('restore_routines')
            if not proposal:
                raise ClarificationNeeded
        else:
            proposal = deepcopy(public) if public is not None else routines.to_public(routines.default_internal())
            routine = _one([item for item in proposal if item['id'] == args['routine']])
            self._edit(routine['exercises'], args)
        remaining(deadline)
        try:
            return self.service.propose_routines(proposal, expected_version=version, deadline=deadline)
        except StaleAgentRoutine:
            raise
        except Blocked:
            raise ClarificationNeeded from None

    @staticmethod
    def _edit(exercises, args):
        action, name = args['action'], args['exercise']
        matches = _exercise_matches(exercises, name)
        if action == 'add_exercise':
            if matches:
                raise ClarificationNeeded
            exercises.append({'name': name, 'sets': 3, 'reps_min': 8, 'reps_max': 12, 'rest_seconds': 150})
            return
        exercise = _one(matches)
        ix = exercises.index(exercise)
        if action == 'remove_exercise':
            exercises.pop(ix)
        elif action == 'replace_exercise':
            if _exercise_matches(exercises, args['replacement']):
                raise ClarificationNeeded
            exercises[ix] = {key: value for key, value in exercise.items() if key not in equipment.fields(exercise)}
            exercises[ix]['name'] = args['replacement']
        elif action == 'move_exercise':
            if args['position'] > len(exercises):
                raise ClarificationNeeded
            exercises.insert(args['position'] - 1, exercises.pop(ix))
        elif action == 'update_targets':
            exercise.update({target: args[key] for key, target in TARGET_KEYS.items() if key in args})
        elif action == 'add_equipment':
            if (name, args['equipment']) not in {(family.local, machine.local)
                                                 for family in equipment_grouping.CATALOG for machine in family.machines}:
                raise ClarificationNeeded
            exercises.append({'name': f"{args['equipment']} {name}",
                              **{key: exercise[key] for key in equipment_grouping.PLAN_FIELDS}})
