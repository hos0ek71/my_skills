"""Snapshot-only metrics for the routine review. No database or provider access."""

from collections import Counter, defaultdict
from datetime import date, timedelta

from . import equipment_grouping, progress


MUSCLES = {'chest': '가슴', 'shoulders': '어깨', 'back': '등', 'arms': '팔',
           'legs': '하체', 'core': '코어'}
# Only whole known names are mapped. A custom exercise that contains a name is not a match.
MOVEMENTS = {
    '바벨 인클라인 벤치프레스': ('chest', ('shoulders', 'arms'), '가슴 밀기'),
    '벤치프레스': ('chest', ('shoulders', 'arms'), '가슴 밀기'),
    '체스트프레스': ('chest', ('shoulders', 'arms'), '가슴 밀기'),
    '딥스': ('chest', ('arms', 'shoulders'), '딥스'),
    '아이소 레터럴 숄더프레스': ('shoulders', ('arms',), '어깨 밀기'),
    'OHP': ('shoulders', ('arms',), '어깨 밀기'),
    '숄더프레스': ('shoulders', ('arms',), '어깨 밀기'),
    '케이블 사레레': ('shoulders', (), '어깨 벌리기'),
    '벤트오버 레이즈': ('shoulders', ('back',), '어깨 뒤쪽 벌리기'),
    '케이블 푸시다운': ('arms', (), '팔 펴기'),
    '시티드 컬 (머신)': ('arms', (), '팔 굽히기'),
    '풀업': ('back', ('arms',), '수직 당기기'),
    '랫풀다운': ('back', ('arms',), '수직 당기기'),
    '하이로우': ('back', ('arms',), '로우'),
    '티바로우': ('back', ('arms',), '로우'),
    '케이블 로우': ('back', ('arms',), '로우'),
    '스쿼트': ('legs', ('core',), '스쿼트'),
    '레그프레스': ('legs', (), '무릎과 고관절 펴기'),
    '플랭크': ('core', (), '몸통 안정화'),
}


def movement(name):
    grouped = equipment_grouping.NAMES.get(equipment_grouping.key(name))
    return MOVEMENTS.get(grouped[0].local if grouped else name)


def muscle_counts():
    return dict.fromkeys(MUSCLES, 0)


def windows(today):
    monday = today - timedelta(days=today.weekday())
    return {'previous': (monday - timedelta(weeks=8), monday - timedelta(weeks=4)),
            'recent': (monday - timedelta(weeks=4), monday),
            'current_week': (monday, today + timedelta(days=1))}


def count_period(rows, start, stop):
    counts = {'direct_sets': muscle_counts(), 'assisting_sets': muscle_counts()}
    days = defaultdict(set)
    direct_days = defaultdict(set)
    recorded_days = set()
    weekly = defaultdict(lambda: {'direct_sets': muscle_counts(), 'assisting_sets': muscle_counts(),
                                 'days': defaultdict(set)})
    unmapped_sets = 0
    for row in rows:
        day = date.fromisoformat(row['date'])
        if not start <= day < stop:
            continue
        sets = len(row['record']['reps'])
        recorded_days.add(day)
        muscles = movement(row['exercise'])
        if not muscles:
            unmapped_sets += sets
            continue
        primary, helpers, _ = muscles
        part = weekly[(day - timedelta(days=day.weekday())).isoformat()]
        for muscle, role in [(primary, 'direct_sets'), *((helper, 'assisting_sets') for helper in helpers)]:
            counts[role][muscle] += sets
            days[muscle].add(day)
            part[role][muscle] += sets
            part['days'][muscle].add(day)
        direct_days[primary].add(day)
    weeks = []
    for offset in range(0, (stop - start).days, 7):
        week = (start + timedelta(days=offset)).isoformat()
        part = weekly[week]
        weeks.append({'start': week, 'direct_sets': part['direct_sets'],
                      'assisting_sets': part['assisting_sets'],
                      'days_by_muscle': {m: len(part['days'][m]) for m in MUSCLES}})
    dates = {m: sorted(days[m]) for m in MUSCLES}
    gaps = {m: [(b - a).days for a, b in zip(seq, seq[1:])] for m, seq in dates.items()}
    return {**counts, 'start': start.isoformat(), 'end': (stop - timedelta(days=1)).isoformat(),
            'recorded_days': len(recorded_days), 'unmapped_sets': unmapped_sets, 'weeks': weeks,
            'days_by_muscle': {m: len(days[m]) for m in MUSCLES},
            'direct_days_by_muscle': {m: len(direct_days[m]) for m in MUSCLES},
            'intervals_days': gaps}


def weekly_plan(routines, ids):
    if not ids:
        return None
    direct, assisting, sessions = muscle_counts(), muscle_counts(), muscle_counts()
    for routine_id in ids:
        touched = set()
        for exercise in routines[routine_id]['exercises']:
            muscles = movement(exercise['name'])
            if not muscles:
                continue
            primary, helpers, _ = muscles
            direct[primary] += exercise['sets']
            touched.add(primary)
            for helper in helpers:
                assisting[helper] += exercise['sets']
                touched.add(helper)
        for m in touched:
            sessions[m] += 1
    return {'direct_sets': direct, 'assisting_sets': assisting, 'sessions_by_muscle': sessions}


def tracks(exercise, routine_id, rows, today, version):
    """Never pool different options, units of unknown scale, or changed routine versions."""
    by_track = defaultdict(list)
    options = {option['id']: option['label'] for option in exercise.get('equipment_options', ())}
    excluded = Counter()
    unassignable = 0
    for row in rows:
        if row['routine'] != routine_id:
            continue
        slot = row.get('slot_id')
        if slot:
            if slot != exercise.get('slot_id'):
                continue
        elif row['exercise'] not in (exercise['name'], exercise.get('legacy_name')):
            continue
        option = row.get('equipment_id')
        if (options and option not in options) or (not options and option):
            unassignable += 1
            continue
        if row['record'].get('source') == 'drive-import' or row.get('routine_version') not in (None, version):
            excluded[option] += 1
            continue
        record = row['record']
        # Known kg/lb are comparable after progress.Session's conversion. A number in an
        # unspecified unit can be compared only against the same unspecified scale.
        unit_class = ('bodyweight' if record.get('bodyweight') else
                      'mass' if record.get('unit') in ('kg', 'lb') else 'unspecified')
        by_track[(option or '', unit_class, row.get('routine_version') is not None)].append(row)
    series = []
    for (option, unit_class, version_known), records in sorted(by_track.items()):
        records.sort(key=lambda r: r['date'])
        current = progress.analyze(exercise['name'], records, exercise['sets'], exercise['reps_min'],
                                   exercise['reps_max'], today, detail=True)
        latest = current['sessions'][-1]
        window_start = progress.comparison_start(date.fromisoformat(latest['date'])).isoformat()
        segment = [s for s in current['sessions'] if latest['segment'] is not None
                   and s['segment'] == latest['segment'] and
                   s['date'] >= window_start]
        tops = [all(rep >= exercise['reps_max'] for rep in s['reps'][:exercise['sets']]) for s in segment]
        series.append({'exercise': exercise['name'], 'equipment_id': option or None,
                       'equipment': options.get(option), 'unit_class': unit_class,
                       'kind': current['kind'], 'samples': len(records),
                       'comparable_samples': len(segment), 'version_known': version_known,
                       'window_start': window_start, 'last_date': latest['date'], 'last_reps': latest['reps'],
                       'last_load': current['latest']['weights'], 'last_volume': latest['volume'],
                       'status': current['status']['code'], 'label': current['status']['label'],
                       'detail': current['status']['detail'],
                       'three_at_top': len(tops) >= 3 and all(tops[-3:]),
                       'three_extra': len(segment) >= 3 and all(len(s['reps']) > exercise['sets']
                                                               for s in segment[-3:])})
    return series, excluded, unassignable


def composition_counts(routines):
    patterns = Counter()
    unmapped = set()
    mapped = 0
    overlaps = {}
    for routine_id, routine in routines.items():
        local_patterns = Counter()
        for exercise in routine['exercises']:
            group = movement(exercise['name'])
            if group:
                mapped += 1
                local_patterns[group[2]] += 1
            else:
                unmapped.add(exercise['name'])
        patterns.update(local_patterns)
        repeated = [pattern for pattern, count in local_patterns.items() if count > 1]
        if repeated:
            overlaps[routine_id] = repeated
    return mapped, dict(sorted(patterns.items())), sorted(unmapped), overlaps
