"""Routine definitions: the editable (public) format, validation and a readable change summary.

Public format, in display order, as sent and received by the routine tools:
  [{"id": "PUSH A", "label": "가슴 · PUSH A", "body": "가슴 + 삼두", "note": "",
    "exercises": [{"name": "벤치프레스", "sets": 3, "reps_min": 8, "reps_max": 12, "rest_seconds": 150}]}]
Internal format (config/routines.json and the services): {id: {label, body, note, exercises: [[name, sets, min, max, rest]]}}.
"""

import json
import re
from pathlib import Path

from . import equipment
from .workbook import Blocked

DEFAULT_FILE = Path(__file__).resolve().parents[1] / 'config' / 'routines.json'
LIMITS = {
    'routines': 20, 'exercises_per_routine': 12, 'sets': (1, 5), 'reps': (1, 100), 'rest_seconds': (15, 600),
    'id_length': 30, 'name_length': 40, 'note_length': 200,
}


def default_internal():
    return json.loads(DEFAULT_FILE.read_text(encoding='utf-8'))


def to_public(internal):
    return [
        {'id': rid, 'label': cfg['label'], 'body': cfg.get('body', cfg['label']), 'note': cfg.get('note', ''),
         'exercises': [{'name': n, 'sets': s, 'reps_min': lo, 'reps_max': hi, 'rest_seconds': rest,
                        **cfg.get('equipment', {}).get(n, {})}
                       for n, s, lo, hi, rest in cfg['exercises']]}
        for rid, cfg in internal.items()
    ]


def to_internal(public):
    result = {
        r['id']: {'label': r['label'], 'body': r['body'], 'note': r['note'],
                  'exercises': [[e['name'], e['sets'], e['reps_min'], e['reps_max'], e['rest_seconds']] for e in r['exercises']]}
        for r in public
    }
    for routine in public:
        entries = {exercise['name']: equipment.fields(exercise) for exercise in routine['exercises'] if equipment.fields(exercise)}
        if entries:
            result[routine['id']]['equipment'] = entries
    return result


def _text(value, field, limit, *, required=True, default=''):
    if value is None:
        value = default
    if not isinstance(value, str):
        raise Blocked(f'{field}: 문자열이어야 합니다.')
    value = ' '.join(value.split())
    if required and not value:
        raise Blocked(f'{field}: 비어 있습니다.')
    if len(value) > limit:
        raise Blocked(f'{field}: {limit}자 이하로 써 주세요.')
    if ':' in value or any(ord(c) < 32 for c in value):
        raise Blocked(f'{field}: 쌍점(:)이나 제어 문자는 쓸 수 없습니다.')
    return value


def _number(value, field, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
        raise Blocked(f'{field}: 정수여야 합니다.')
    if not low <= int(value) <= high:
        raise Blocked(f'{field}: {low}~{high} 사이여야 합니다.')
    return int(value)


def validate(routines, *, before_grouping=False):
    """Return the routines in canonical public form, or raise Blocked naming the first problem."""
    if not isinstance(routines, list) or not routines:
        raise Blocked('routines: 루틴 목록 전체(배열)를 보내 주세요.')
    if len(routines) > LIMITS['routines']:
        raise Blocked(f"루틴은 {LIMITS['routines']}개까지 만들 수 있습니다.")
    seen, slots, result = set(), set(), []
    for i, routine in enumerate(routines, 1):
        if not isinstance(routine, dict):
            raise Blocked(f'{i}번째 루틴: 객체여야 합니다.')
        rid = _text(routine.get('id'), f'{i}번째 루틴 id', LIMITS['id_length'])
        if rid in seen:
            raise Blocked(f'{rid}: 루틴 id가 중복됩니다.')
        seen.add(rid)
        label = _text(routine.get('label'), f'{rid} label', LIMITS['name_length'], default=rid)
        body = _text(routine.get('body'), f'{rid} body', LIMITS['name_length'], default=label)
        note = _text(routine.get('note'), f'{rid} note', LIMITS['note_length'], required=False)
        exercises = routine.get('exercises') or []
        limit = LIMITS['exercises_per_routine'] * (2 if before_grouping else 1)
        if not isinstance(exercises, list) or len(exercises) > limit:
            raise Blocked(f'{rid}: 종목은 {limit}개까지 넣을 수 있습니다.')
        names, items = set(), []
        for exercise in exercises:
            if not isinstance(exercise, dict):
                raise Blocked(f'{rid}: 종목은 객체여야 합니다.')
            name = _text(exercise.get('name'), f'{rid} 종목 이름', LIMITS['name_length'])
            if name in names and not before_grouping:
                raise Blocked(f'{rid}: {name} 종목이 중복됩니다.')
            names.add(name)
            sets = _number(exercise.get('sets'), f'{rid} {name} sets', *LIMITS['sets'])
            low = _number(exercise.get('reps_min'), f'{rid} {name} reps_min', *LIMITS['reps'])
            high = _number(exercise.get('reps_max'), f'{rid} {name} reps_max', *LIMITS['reps'])
            if low > high:
                raise Blocked(f'{rid} {name}: reps_min이 reps_max보다 큽니다.')
            rest = _number(exercise.get('rest_seconds'), f'{rid} {name} rest_seconds', *LIMITS['rest_seconds'])
            options = equipment.validate(exercise, _text)
            if options:
                slot = options['slot_id']
                if slot in slots:
                    raise Blocked(f'{rid}: 기구 슬롯 ID가 중복됩니다.')
                slots.add(slot)
            items.append({'name': name, 'sets': sets, 'reps_min': low, 'reps_max': high,
                          'rest_seconds': rest, **options})
        result.append({'id': rid, 'label': label, 'body': body, 'note': note, 'exercises': items})
    return result


def _key(name):
    return re.sub(r'[\s()·\-_/]+', '', name).lower()


def _similar(name, known):
    k = _key(name)
    return sorted(n for n in known if n != name and (_key(n) == k or (len(k) >= 2 and (k in _key(n) or _key(n) in k))))


def _plan(e):
    rest = e['rest_seconds']
    rest_text = f'{rest // 60}분' + (f' {rest % 60}초' if rest % 60 else '') if rest >= 60 else f'{rest}초'
    return f"{e['sets']}×{e['reps_min']}~{e['reps_max']} · 휴식 {rest_text}"


def _option_summary(exercise):
    options = ', '.join(equipment.option_map(exercise).values())
    default = equipment.option_map(exercise).get(exercise.get('default_equipment_id'))
    return (options or '선택 기구 없음') + (f' (기본 {default})' if default else '')


def summarize(old, new, known_exercises):
    """Readable change list plus history-link warnings for a proposed full routine set."""
    old_by_id = {r['id']: r for r in old}
    new_by_id = {r['id']: r for r in new}
    lines = []
    for r in new:
        if r['id'] not in old_by_id:
            lines.append(f"루틴 추가: {r['id']} ({r['label']}) · {len(r['exercises'])}종목: "
                         + (', '.join(e['name'] for e in r['exercises']) or '휴식'))
    for r in old:
        if r['id'] not in new_by_id:
            lines.append(f"루틴 삭제: {r['id']} ({r['label']})")
    for r in new:
        before = old_by_id.get(r['id'])
        if not before:
            continue
        for field, title in (('label', '표시 이름'), ('body', '부위'), ('note', '메모')):
            if before[field] != r[field]:
                lines.append(f"{r['id']}: {title} '{before[field]}' → '{r[field]}'")
        old_ex = {e['name']: e for e in before['exercises']}
        new_ex = {e['name']: e for e in r['exercises']}
        for e in r['exercises']:
            if e['name'] not in old_ex:
                lines.append(f"{r['id']}: 종목 추가 · {e['name']} {_plan(e)}")
                if e.get('equipment_options'):
                    lines.append(f"{r['id']}: {e['name']} 기구 · {_option_summary(e)}")
            elif _plan(old_ex[e['name']]) != _plan(e):
                lines.append(f"{r['id']}: {e['name']} {_plan(old_ex[e['name']])} → {_plan(e)}")
            if e['name'] in old_ex and equipment.fields(old_ex[e['name']]) != equipment.fields(e):
                lines.append(f"{r['id']}: {e['name']} 기구 · {_option_summary(old_ex[e['name']])} → {_option_summary(e)}")
        for e in before['exercises']:
            if e['name'] not in new_ex:
                lines.append(f"{r['id']}: 종목 삭제 · {e['name']}")
                if e.get('equipment_options'):
                    lines.append(f"{r['id']}: {e['name']} 기구 입력·이력은 보존됩니다.")
        kept_old = [e['name'] for e in before['exercises'] if e['name'] in new_ex]
        kept_new = [e['name'] for e in r['exercises'] if e['name'] in old_ex]
        if kept_old != kept_new:
            lines.append(f"{r['id']}: 종목 순서 변경")
    if [r['id'] for r in old if r['id'] in new_by_id] != [r['id'] for r in new if r['id'] in old_by_id]:
        lines.append('루틴 순서 변경')

    known = set(known_exercises)
    new_names = list(dict.fromkeys(e['name'] for r in new for e in r['exercises']))
    no_history = [n for n in new_names if n not in known]
    old_names = {e['name'] for r in old for e in r['exercises']}
    dropped = sorted((old_names - set(new_names)) & known)
    warnings = []
    for name in no_history:
        similar = _similar(name, known)
        warnings.append(f"'{name}'은(는) 기록이 없는 새 종목입니다."
                        + (f" 기존 종목 {', '.join(repr(s) for s in similar)}과(와) 같은 운동이면 그 이름을 그대로 써야 지난 기록이 이어집니다." if similar else ''))
    if dropped:
        warnings.append(f"새 루틴에서 빠지는 기록 있는 종목: {', '.join(dropped)} (지난 기록은 보존됩니다)")
    return {'lines': lines, 'warnings': warnings, 'new_exercises_without_history': no_history,
            'dropped_exercises_with_history': dropped}
