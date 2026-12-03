"""Validation and identity for configurable equipment slots."""

import re

from .workbook import Blocked

UNSPECIFIED = 'unspecified'
FIELDS = ('slot_id', 'legacy_name', 'equipment_options', 'default_equipment_id')
READ_ONLY = '기구 운동 기록을 읽기 전용으로 열었습니다. 잠시 후 다시 시도하세요.'
REFRESH_DRAFT = '기구 선택이 바뀌었거나 이전 편집 화면입니다. 임시 기록을 다시 열어 주세요.'
HIGH_ROW = {
    'routine': 'PULL B',
    'name': '하이로우',
    'slot_id': 'pull-b-high-row',
    'legacy_name': '하이로우',
    'default_equipment_id': 'life-fitness',
    'equipment_options': [
        {'id': 'life-fitness', 'label': '라이프 피트니스 (Life Fitness)'},
        {'id': 'nautilus', 'label': '너틸러스 (Nautilus)'},
    ],
}


def fields(exercise):
    return {field: exercise[field] for field in FIELDS if field in exercise}


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,47}', value) or value == UNSPECIFIED:
        raise Blocked('기구 및 슬롯 ID는 소문자, 숫자, 하이픈, 밑줄을 써서 1~48자로 입력하세요.')
    return value


def option_map(exercise):
    return {option['id']: option['label'] for option in exercise.get('equipment_options', [])}


def validate(exercise, text):
    if not fields(exercise):
        return {}
    slot = identity(exercise.get('slot_id'))
    anchor = text(exercise.get('legacy_name'), '기구 미지정 이력 이름', 40)
    incoming = exercise.get('equipment_options')
    if not isinstance(incoming, list) or len(incoming) > 12:
        raise Blocked('기구 옵션은 최대 12개의 목록이어야 합니다.')
    options = []
    for option in incoming:
        if not isinstance(option, dict):
            raise Blocked('기구 옵션은 객체여야 합니다.')
        options.append({'id': identity(option.get('id')), 'label': text(option.get('label'), '기구 이름', 80)})
    ids = {option['id'] for option in options}
    if len(ids) != len(options) or len({option['label'] for option in options}) != len(options):
        raise Blocked('기구 ID와 이름은 슬롯 안에서 중복될 수 없습니다.')
    result = {'slot_id': slot, 'legacy_name': anchor, 'equipment_options': options}
    default = exercise.get('default_equipment_id')
    if default is not None:
        if identity(default) not in ids:
            raise Blocked('기본 기구는 허용된 기구여야 합니다.')
        result['default_equipment_id'] = default
    return result


def preserve_fields(incoming, previous):
    """Keep configured slots when an older client sends the existing names."""
    by_routine = {routine['id']: routine for routine in previous}
    if not isinstance(incoming, list):
        return incoming
    result = []
    for routine in incoming:
        if not isinstance(routine, dict) or not isinstance(routine.get('id'), str) or not isinstance(routine.get('exercises'), list):
            result.append(routine)
            continue
        routine_id = ' '.join(routine['id'].split())
        existing = {e['name']: fields(e) for e in by_routine.get(routine_id, {}).get('exercises', [])}
        exercises = []
        for exercise in routine['exercises']:
            if isinstance(exercise, dict) and isinstance(exercise.get('name'), str) and not fields(exercise):
                exercise = {**exercise, **existing.get(' '.join(exercise['name'].split()), {})}
            exercises.append(exercise)
        result.append({**routine, 'exercises': exercises})
    return result


def restore_fields(routines, current):
    """Express a deliberate opt-out when restoring a version older than an active slot."""
    current_by_routine = {routine['id']: routine['exercises'] for routine in current}
    result = []
    for routine in routines:
        active = {e['name']: e for e in current_by_routine.get(routine['id'], []) if e.get('equipment_options')}
        archived = []
        used = {e['slot_id'] for e in routine['exercises'] if 'slot_id' in e}
        for exercise in routine['exercises']:
            option = active.get(exercise['name'])
            if option and option['slot_id'] not in used and 'slot_id' not in exercise:
                exercise = {**exercise, 'slot_id': option['slot_id'], 'legacy_name': option['legacy_name'],
                            'equipment_options': []}
            archived.append(exercise)
        result.append({**routine, 'exercises': archived})
    return result


def active_sets(slot, equipment_id, selection_id):
    drafts = slot.get('equipment_drafts')
    picked = drafts.get(equipment_id) if isinstance(drafts, dict) else None
    if (slot.get('selected_equipment_id') != equipment_id or not selection_id
            or slot.get('selection_id') != selection_id or not isinstance(picked, dict)
            or picked.get('done') is not True or not isinstance(picked.get('sets'), list)):
        raise Blocked(REFRESH_DRAFT)
    return [row for row in picked['sets'] if isinstance(row, dict) and row.get('active') is True]
