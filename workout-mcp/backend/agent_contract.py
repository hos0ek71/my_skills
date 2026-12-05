"""Server-owned model tool profiles and canonical Workout plans."""

from dataclasses import dataclass

from .agent_tools import CHANGE, TARGET_KEYS, ClarificationNeeded
from .routines import LIMITS


def enum(*values):
    return {'type': 'string', 'enum': values}


def tool(name, description, properties=None, required=()):
    return {
        'type': 'function',
        'function': {
            'name': name,
            'description': description,
            'parameters': {
                'type': 'object', 'properties': properties or {},
                'required': list(required), 'additionalProperties': False,
            },
        },
    }


ROUTINES = enum('PUSH A', 'PULL A', 'PULL B')
EXERCISES = enum('풀업', '벤치프레스', '하이로우', '랫풀다운')
BRANDS = enum('너틸러스', '라이프 피트니스')
OPTIMIZED_CHANGE_PROPERTIES = {
    'action': enum('add_exercise', 'replace_exercise', 'add_equipment', 'remove_exercise',
                   'move_exercise', 'update_targets', 'restore_previous'),
    'routine': ROUTINES,
    'exercise': {**EXERCISES, 'description': 'Existing or added exercise.'},
    'replacement': {**EXERCISES, 'description': 'New exercise for replace_exercise.'},
    'equipment': {**BRANDS, 'description': 'Brand for add_equipment.'},
    'position': {'type': 'integer', 'minimum': 1, 'description': 'Final position, 1-based.'},
    'sets': {'type': 'integer', 'minimum': 1},
    'rep_min': {'type': 'integer', 'minimum': 1},
    'rep_max': {'type': 'integer', 'minimum': 1},
    'rest_seconds': {'type': 'integer', 'minimum': 1},
}
OPTIMIZED_TOOLS = [
    tool('open_workout', "Today's workout choices or last performed dates per routine (오늘, 마지막 운동일)."),
    tool('list_routines', 'Read all current routine contents together, without a day or last-date filter.'),
    tool('get_routine', 'Read the exercises of one named routine.',
         {'routine': ROUTINES}, ('routine',)),
    tool('get_progress', 'Read exercise history or progression. If two brands are requested, call once per brand.',
         {'exercise': EXERCISES, 'equipment': BRANDS}, ('exercise',)),
    tool('propose_routine_change',
         'Preview one change. restore_previous takes action alone. Otherwise pass routine and exercise. '
         'A named brand added to an exercise is add_equipment. Use only requested fields. '
         'For add_exercise and remove_exercise pass no other fields.',
         OPTIMIZED_CHANGE_PROPERTIES, ('action',)),
]


COMPARE = 'compare_progress'
ADD_EQUIPMENT = 'propose_add_equipment'
RESTORE = 'propose_restore_previous'


@dataclass(frozen=True)
class ToolProfile:
    comparison: bool = False
    equipment: str = 'A'
    restore: str = 'A'


BASELINE = ToolProfile()


def tool_definitions(profile):
    if profile == BASELINE:
        return OPTIMIZED_TOOLS

    definitions = OPTIMIZED_TOOLS[:3]
    if profile.comparison:
        definitions.extend((
            tool('get_progress', 'Read history or progression for one exercise and at most one brand.',
                 {'exercise': EXERCISES, 'equipment': BRANDS}, ('exercise',)),
            tool(COMPARE, 'Compare the history of the same exercise for two different named equipment brands.',
                 {'exercise': EXERCISES, 'equipment_a': BRANDS, 'equipment_b': BRANDS},
                 ('exercise', 'equipment_a', 'equipment_b')),
        ))
    else:
        definitions.append(OPTIMIZED_TOOLS[3])

    deployed = OPTIMIZED_TOOLS[4]['function']
    properties = dict(OPTIMIZED_CHANGE_PROPERTIES)
    actions = list(properties['action']['enum'])
    description = ['Preview one change.']
    if profile.restore == 'C':
        actions.remove('restore_previous')
    elif profile.restore == 'B':
        description.append('For the immediately previous saved version (직전 or 바로 이전), including '
                           'a question asking what would change, use restore_previous with action alone.')
    else:
        description.append('restore_previous takes action alone.')
    description.append('Otherwise pass routine and exercise.' if profile.restore != 'C'
                       else 'Pass routine and exercise.')
    if profile.equipment == 'C':
        actions.remove('add_equipment')
        properties.pop('equipment')
        description.append('Use add_exercise only to add a new exercise without a named brand.')
    elif profile.equipment == 'B':
        description.append('Use add_exercise for a new exercise without a brand. Use add_equipment to add '
                           'a brand option to an existing exercise. For example, in "PULL B 하이로우에 '
                           '너틸러스 기구 추가", pass routine=PULL B, exercise=하이로우 and equipment=너틸러스.')
    else:
        description.append('A named brand added to an exercise is add_equipment.')
    description.append('Use only requested fields. For add_exercise and remove_exercise pass no other fields.')
    properties['action'] = enum(*actions)
    definitions.append(OPTIMIZED_TOOLS[4] if profile.equipment == profile.restore == 'A'
                       else tool(CHANGE, ' '.join(description), properties, deployed['parameters']['required']))
    if profile.equipment == 'C':
        definitions.append(tool(
            ADD_EQUIPMENT, 'Preview adding a named equipment option to an existing exercise in one routine.',
            {'routine': ROUTINES, 'exercise': EXERCISES, 'equipment': BRANDS},
            ('routine', 'exercise', 'equipment'),
        ))
    if profile.restore == 'C':
        definitions.append(tool(
            RESTORE, 'Preview restoring the immediately previous saved routine version '
                     '(직전, 바로 이전), including what would change. Takes no arguments.',
        ))
    return definitions


def schemas(profile):
    return {entry['function']['name']: entry['function']['parameters'] for entry in tool_definitions(profile)}


SCHEMAS = schemas(BASELINE)
CHANGE_FIELDS = {
    'add_exercise': set(), 'replace_exercise': {'replacement'}, 'add_equipment': {'equipment'},
    'remove_exercise': set(), 'move_exercise': {'position'},
}
RANGES = {key: LIMITS['reps'] for key in ('rep_min', 'rep_max')}
RANGES.update(sets=LIMITS['sets'], position=(1, LIMITS['exercises_per_routine']),
              rest_seconds=LIMITS['rest_seconds'])


def check_arguments(name, args, schema):
    if type(args) is not dict or args.keys() - schema['properties'].keys():
        raise ValueError
    for key, value in args.items():
        field = schema['properties'][key]
        if 'enum' in field and (type(value) is not str or value not in field['enum']):
            raise ValueError
        if key in RANGES and (type(value) is not int or not RANGES[key][0] <= value <= RANGES[key][1]):
            raise ValueError
    if not set(schema['required']) <= args.keys():
        raise ClarificationNeeded
    if name != CHANGE:
        return
    action = args['action']
    common = {'action', 'routine', 'exercise'}
    if action == 'restore_previous':
        required = allowed = {'action'}
    elif action == 'update_targets':
        required, allowed = common, common | TARGET_KEYS.keys()
        if not TARGET_KEYS.keys() & args.keys():
            raise ClarificationNeeded
    else:
        required = allowed = common | CHANGE_FIELDS[action]
    if args.keys() - allowed:
        raise ValueError
    if not required <= args.keys():
        raise ClarificationNeeded


def normalize(calls):
    plan = []
    for name, args in calls:
        if name == COMPARE:
            plan.extend(('get_progress', {'exercise': args['exercise'], 'equipment': args[key]})
                        for key in ('equipment_a', 'equipment_b'))
        elif name == ADD_EQUIPMENT:
            plan.append((CHANGE, {'action': 'add_equipment', **args}))
        elif name == RESTORE:
            plan.append((CHANGE, {'action': 'restore_previous'}))
        else:
            plan.append((name, args))
    return plan
