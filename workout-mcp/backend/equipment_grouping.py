"""Match full, declared exercise and equipment names in routine proposals."""

import re
from dataclasses import dataclass
from unicodedata import normalize as unicode_normalize
from uuid import uuid4

from . import equipment
from .workbook import Blocked


@dataclass(frozen=True)
class Machine:
    id: str
    local: str
    english: str

    @property
    def label(self):
        return f'{self.local} ({self.english})'


@dataclass(frozen=True)
class Family:
    local: str
    aliases: tuple[str, ...]
    machines: tuple[Machine, ...]


LIFE = Machine('life-fitness', '라이프 피트니스', 'Life Fitness')
NAUTILUS = Machine('nautilus', '너틸러스', 'Nautilus')
HIGH_ROW = Family('하이로우', ('하이 로우', 'High Row'), (LIFE, NAUTILUS))
CATALOG = (
    HIGH_ROW,
    Family('랫풀다운', ('랫 풀다운', 'Lat Pulldown'), (LIFE, NAUTILUS)),
)
PLAN_FIELDS = ('sets', 'reps_min', 'reps_max', 'rest_seconds')


def high_row_preset():
    return {'routine': 'PULL B', 'name': HIGH_ROW.local, 'slot_id': 'pull-b-high-row',
            'legacy_name': HIGH_ROW.local, 'default_equipment_id': LIFE.id,
            'equipment_options': [{'id': machine.id, 'label': machine.label} for machine in HIGH_ROW.machines]}


class GroupingConflict(Blocked):
    """The user must resolve the choice before receiving an apply token."""


def key(name):
    spaced = ' '.join(unicode_normalize('NFC', name).casefold().split())
    return re.sub(r'\s*([()·])\s*', r'\1', spaced)


def _names():
    for family in CATALOG:
        for exercise in (family.local, *family.aliases):
            yield key(exercise), (family, None)
            for machine in family.machines:
                for brand in (machine.local, machine.english):
                    for form in (f'{brand} {exercise}', f'{exercise} {brand}',
                                 f'{exercise} ({brand})', f'{brand} ({exercise})',
                                 f'{exercise} · {brand}', f'{brand} · {exercise}'):
                        yield key(form), (family, machine)


NAMES = dict(_names())
MACHINES = {machine.id: machine for family in CATALOG for machine in family.machines}
LABELS = {key(label): machine for machine in MACHINES.values()
          for label in (machine.local, machine.english, machine.label)}


def _whole_words(aliases):
    return re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(alias) for alias in aliases) + r')(?!\w)')


EXERCISE_WORDS = _whole_words(k for k, (_, machine) in NAMES.items() if machine is None)
BRAND_WORDS = _whole_words(key(label) for machine in MACHINES.values() for label in (machine.local, machine.english))


def _families(row):
    return {NAMES[key(value)][0] for value in (row['name'], row.get('legacy_name')) if value and key(value) in NAMES}


def _matching_ids(options, machine):
    matched = set()
    for option in options:
        label = key(option['label'])
        by_label = LABELS.get(label)
        by_id = MACHINES.get(option['id'])
        if by_label is machine and by_id in (None, machine):
            matched.add(option['id'])
        elif (by_label is machine or by_id is machine
              or any(re.search(rf'(?<!\w){re.escape(word)}(?!\w)', label)
                     for word in (key(machine.local), key(machine.english)))):
            raise GroupingConflict(f'{option["label"]}: {machine.label} 기구와 같은 모델인지 확인해 주세요.')
    return matched


def _older_slots(history, routine_id, anchor, slot_id=None):
    return [
        row for version in history for routine in version if routine['id'] == routine_id
        for row in routine['exercises'] if row.get('legacy_name') == anchor
        and (slot_id is None or row['slot_id'] == slot_id)
    ]


def _add_machine(options, archive, machine):
    ids = _matching_ids(options, machine)
    if len(ids) > 1:
        raise GroupingConflict(f'{machine.label}: 기존 기구 옵션을 하나로 특정할 수 없습니다.')
    if ids:
        return False
    ids = set().union(*(_matching_ids(row['equipment_options'], machine) for row in archive))
    if len(ids) > 1:
        raise GroupingConflict(f'{machine.label}: 보관된 기구 ID를 하나로 특정할 수 없습니다.')
    option_id = next(iter(ids), machine.id)
    if any(option['id'] == option_id for option in options):
        raise GroupingConflict(f'{machine.label}: 기존 옵션과 기구 ID가 겹칩니다.')
    options.append({'id': option_id, 'label': machine.label})
    return True


def _configure(routine_id, anchor, additions, family, history, existing, lines):
    slot_id = anchor.get('slot_id')
    legacy_name = anchor.get('legacy_name', anchor['name'])
    archive = _older_slots(history, routine_id, legacy_name, slot_id)
    past_ids = {row['slot_id'] for row in archive}
    if slot_id is None:
        slot_id = next(iter(past_ids)) if len(past_ids) == 1 else uuid4().hex
    archive = [row for row in archive if row['slot_id'] == slot_id]
    options = list(anchor.get('equipment_options', []))
    default = anchor.get('default_equipment_id')
    original = NAMES.get(key(anchor['name']))
    if not options and existing and original and original[1]:
        _add_machine(options, archive, original[1])
    added = []
    for row, machine in additions:
        if any(row[field] != anchor[field] for field in PLAN_FIELDS):
            raise GroupingConflict(f'{routine_id} · {family.local}: 세트·반복 범위·휴식이 다릅니다. 사용할 목표를 확인해 주세요.')
        if _add_machine(options, archive, machine):
            added.append(machine.label)
        else:
            lines.append(f'{routine_id} · {family.local}: {machine.label} 기구가 이미 등록되어 있습니다.')
    if not added and existing:
        return anchor
    if added:
        lines.append(f'{routine_id} · {family.local}: {", ".join(added)} 기구 추가. '
                     f'{anchor["sets"]}세트, {anchor["reps_min"]}~{anchor["reps_max"]}회, '
                     f'휴식 {anchor["rest_seconds"]}초 유지. 기존 기록과 초안 보존.')
    if default is None and not anchor.get('slot_id'):
        default = options[0]['id']
    return {**anchor, 'slot_id': slot_id, 'legacy_name': legacy_name,
            'display_name': anchor.get('display_name', family.local), 'equipment_options': options,
            **({'default_equipment_id': default} if default is not None else {})}


def _group_routine(routine, previous, history, lines):
    rows = routine['exercises'].copy()
    positions, additions = {}, {}
    old_names = {row['name'] for row in previous}
    present = set().union(*(_families(row) for row in previous))
    for index, row in enumerate(rows):
        name = row['name']
        if name in old_names and name not in positions:
            positions[name] = index
            continue
        if equipment.fields(row):
            # Explicit changes follow the existing validation and confirmation path.
            continue
        normalized = key(name)
        classified = NAMES.get(normalized)
        if not classified:
            possible = {NAMES[match.group()][0] for match in EXERCISE_WORDS.finditer(normalized)}
            if possible and (possible & present or BRAND_WORDS.search(normalized)):
                raise GroupingConflict(f'{routine["id"]} · {name}: 등록된 운동과 기구 이름으로 확인해 주세요.')
            continue
        family, machine = classified
        if machine:
            additions.setdefault(family, []).append((index, row, machine))

    for family, batch in additions.items():
        matches = [row for row in previous if family in _families(row)]
        if len(matches) > 1 or any(len(_families(row)) > 1 for row in matches):
            raise GroupingConflict(f'{routine["id"]} · {family.local}: 기존 슬롯이 여러 개입니다. 연결할 슬롯을 확인해 주세요.')
        if matches:
            before = matches[0]
            index = positions.get(before['name'])
            if index is None or rows[index] != before or (before.get('slot_id') and not before['equipment_options']):
                raise GroupingConflict(f'{routine["id"]} · {family.local}: 기존 슬롯 변경과 기구 추가를 각각 확인해 주세요.')
            anchor = before
        else:
            index, anchor, _ = batch[0]
            batch_indices = {i for i, _, _ in batch}
            if (len({machine for _, _, machine in batch}) > 1
                    or any(family in _families(row) for i, row in enumerate(rows)
                           if row is not None and i not in batch_indices)):
                raise GroupingConflict(f'{routine["id"]} · {family.local}: 연결할 기존 슬롯이 없습니다. 첫 기구를 확인해 주세요.')
        rows[index] = _configure(routine['id'], anchor, [(row, machine) for _, row, machine in batch],
                                 family, history, bool(matches), lines)
        for added_index, _, _ in batch:
            if added_index != index:
                rows[added_index] = None
    return {**routine, 'exercises': [row for row in rows if row is not None]}


def group(routines, previous, history):
    """Group additions against the last applied version and keep archived rows untouched."""
    earlier = {r['id']: r['exercises'] for r in previous}
    lines = []
    grouped = [_group_routine(routine, earlier.get(routine['id'], []), history, lines) for routine in routines]
    return grouped, lines
