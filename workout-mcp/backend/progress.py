"""Per-exercise progressive overload status.

Primary measure: total reps of the target sets (first K) at the same weights, in set order.
A heavier weight after every set reached the top of the rep range is a separate "증량 달성"
event, so the usual rep drop after a weight increase is never shown as a decline.
Thresholds (4/6 sessions, 5%, 21/28/42 days) are app defaults, not physiological cut-offs.
"""

import math
import statistics
from datetime import date, timedelta

LB_TO_KG = 0.45359237
STALE_DAYS = 28
WINDOW_DAYS = 42
STALL_DAYS = 21
SPARK_POINTS = 10

LABELS = {
    'weighted': {'up': '수행 증가', 'down': '수행 감소', 'stall': '새 기록 없음 · 정체 후보', 'hold': '수행 유지'},
    'bodyweight': {'up': '수행 증가', 'down': '수행 감소', 'stall': '새 기록 없음 · 정체 후보', 'hold': '수행 유지'},
    'unweighted': {'up': '반복 증가 추정', 'down': '반복 감소 추정', 'stall': '새 반복 기록 없음', 'hold': '반복 유지'},
}


def _number(value):
    if value in (None, ''):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _fmt(value):
    return format(value, 'g') if value is not None else '—'


class Session:
    def __init__(self, day, record, sets, low, high):
        self.date = date.fromisoformat(day)
        reps = [int(r) for r in record.get('reps') or []]
        raw = record.get('weights') or [record.get('weight')] * len(reps)
        unit = record.get('unit') or ''
        self.reps = reps
        self.unit = unit
        self.bodyweight = bool(record.get('bodyweight'))
        self.shown = [_number(w) for w in raw]  # as typed, for display
        factor = LB_TO_KG if unit == 'lb' else 1
        self.kg = [None if w is None else round(w * factor + 1e-9, 2) for w in self.shown]
        self.complete = len(reps) >= sets
        first_w, first_r = self.kg[:sets], reps[:sets]
        if self.bodyweight:
            self.kind = 'bodyweight'
        elif all(w is None for w in first_w):
            self.kind = 'unweighted'
        elif any(w is None for w in first_w):
            self.kind = 'partial'
        else:
            self.kind = 'weighted'
        self.key = (self.kind, tuple(first_w) if self.kind == 'weighted' else (), sets)
        self.total = sum(first_r)
        self.all_top = self.complete and all(r >= high for r in first_r)
        self.all_low = self.complete and all(r >= low for r in first_r)
        self.top_reached = sum(1 for r in first_r if r >= high)
        known = self.kind == 'weighted' and all(w is not None for w in self.kg)
        self.volume = round(sum(w * r for w, r in zip(self.kg, reps)), 1) if known else None
        e1rm = [w if r == 1 else w * (1 + r / 30) for w, r in zip(first_w, first_r)
                if self.kind == 'weighted' and w and 1 <= r <= 10]
        self.e1rm = round(max(e1rm), 1) if e1rm else None
        self.event = None
        self.excluded = None
        self.pr = None

    def weights_text(self, sets):
        if self.kind == 'bodyweight':
            return '맨몸'
        if self.kind == 'unweighted':
            return '중량 미기록'
        shown = self.shown[:sets]
        unit = ' ' + self.unit if self.unit else ''
        if len(set(shown)) == 1:
            return _fmt(shown[0]) + unit
        return ' / '.join(_fmt(w) for w in shown) + unit

    def heavier_than(self, other):
        new, old = self.key[1], other.key[1]
        return (self.kind == other.kind == 'weighted' and len(new) == len(old)
                and all(a >= b for a, b in zip(new, old)) and any(a > b for a, b in zip(new, old)))


def _segments(sessions):
    """Split comparable sessions into runs with the same weights and target sets."""
    segments, previous = [], None
    for s in sessions:
        if not s.complete:
            s.excluded = '목표 세트 미완료'
            continue
        if s.kind == 'partial':
            s.excluded = '일부 중량 미기록'
            continue
        gap = previous is not None and (s.date - previous.date).days > STALE_DAYS
        if segments and not gap and s.key == segments[-1]['key']:
            segments[-1]['sessions'].append(s)
            if segments[-1]['pending'] and len(segments[-1]['sessions']) <= 3 and s.all_low:
                s.event, segments[-1]['pending'] = 'weight_up', False
        else:
            pending = False
            if previous is None:
                s.event = None
            elif gap:
                s.event = 'gap'
            elif s.heavier_than(previous) and previous.all_top:
                if s.all_low:
                    s.event = 'weight_up'
                else:
                    s.event, pending = 'adapting', True
            else:
                s.event = 'new_config'
            segments.append({'key': s.key, 'sessions': [s], 'pending': pending})
        previous = s
    return segments


def _mark_prs(sessions, sets):
    best_at_weight, best_single = {}, 0
    for s in sessions:
        if s.kind == 'weighted':
            found = None
            for w, r in zip(s.kg[:sets], s.reps[:sets]):
                if w in best_at_weight and r > best_at_weight[w] and (found is None or w > found[0]):
                    found = (w, r)
            for w, r in zip(s.kg, s.reps):
                if w is not None:
                    best_at_weight[w] = max(best_at_weight.get(w, 0), r)
            if found:
                shown = s.shown[s.kg.index(found[0])]
                s.pr = f"{_fmt(shown)}{' ' + s.unit if s.unit else ''} {found[1]}회 · 같은 중량 반복 PR"
        elif s.kind == 'bodyweight' and s.reps:
            top = max(s.reps)
            if best_single and top > best_single:
                s.pr = f'한 세트 {top}회 · 최고 반복 PR'
            best_single = max(best_single, top)


def comparison_start(last_day):
    return last_day - timedelta(days=WINDOW_DAYS)


def _status(kind, latest, segment, today):
    labels = LABELS.get(kind, LABELS['weighted'])
    if (today - latest.date).days > STALE_DAYS:
        return 'stale', '최근 기록 없음', f'마지막 기록 {latest.date.isoformat()}'
    if latest.excluded:
        return 'incomplete', latest.excluded, '이 기록은 추세 비교에서 빠집니다.'
    runs = segment['sessions']
    if latest.event == 'weight_up':
        return 'weight_up', '증량 달성', '직전 중량에서 모든 세트가 범위 상단에 닿았고, 새 중량에서 모든 세트가 하단 이상입니다.'
    if segment['pending']:
        return 'adapting', '새 중량 적응 중', '새 중량에서 모든 세트가 반복 범위 하단에 닿으면 증량 달성입니다.'
    start = comparison_start(latest.date)
    window = [s for s in runs if s.date >= start]
    totals = [s.total for s in window]
    if len(window) < 4:
        return 'collecting', '기준 수집 중', f'같은 중량으로 {len(window)}회 기록 · 4회부터 추세를 판정합니다.'
    m = 3 if len(window) >= 6 else 2
    before, after = statistics.median(totals[-2 * m:-m]), statistics.median(totals[-m:])
    threshold = max(1, math.ceil(0.05 * before))
    delta = after - before
    detail = f'최근 {m}회 중앙값 {_fmt(after)}회 · 그 전 {m}회 {_fmt(before)}회'
    if delta >= threshold and totals[-1] >= before + threshold:
        return 'up', labels['up'], detail
    if len(window) >= 6 and delta <= -threshold and all(t <= before - threshold for t in totals[-2:]):
        return 'down', labels['down'], detail
    best = max(totals)
    first_best = next(s for s in window if s.total == best)
    after_best = sum(1 for s in window if s.date > first_best.date)
    if abs(delta) < threshold and (latest.date - first_best.date).days >= STALL_DAYS and after_best >= 3:
        return 'stall', labels['stall'], f'{first_best.date.isoformat()} {best}회 이후 {after_best}회 동안 넘지 못했습니다.'
    return 'hold', labels['hold'], detail


def analyze(name, records, sets, low, high, today, *, detail=False):
    """records: [{'date': 'YYYY-MM-DD', 'record': {...}}] in date order."""
    today = date.fromisoformat(today) if isinstance(today, str) else today
    result = {'name': name, 'target': {'sets': sets, 'reps_min': low, 'reps_max': high},
              'basis': f'같은 중량에서 목표 {sets}세트 총 반복수'}
    sessions = [Session(r['date'], r['record'], sets, low, high) for r in records if r['record'].get('reps')]
    if not sessions:
        return {**result, 'kind': None, 'status': {'code': 'none', 'label': '기록 없음', 'detail': ''},
                'latest': None, 'spark': [], **({'sessions': []} if detail else {})}
    segments = _segments(sessions)
    _mark_prs(sessions, sets)
    latest = sessions[-1]
    segment = segments[-1] if segments else {'sessions': [], 'pending': False}
    kind = latest.kind if latest.kind != 'partial' else 'weighted'
    code, label, why = _status(kind, latest, segment, today)
    runs = segment['sessions']
    in_segment = latest in runs
    previous = runs[runs.index(latest) - 1] if in_segment and runs.index(latest) > 0 else None
    result.update({
        'kind': kind,
        'status': {'code': code, 'label': label, 'detail': why},
        'latest': {
            'date': latest.date.isoformat(), 'weights': latest.weights_text(sets), 'reps': latest.reps,
            'total': latest.total, 'delta': latest.total - previous.total if previous else None,
            'top_reached': latest.top_reached, 'pr': latest.pr, 'volume': latest.volume, 'e1rm': latest.e1rm,
        },
        # The latest comparable run, even when the newest record itself is excluded or old.
        'spark': [s.total for s in runs if runs and (runs[-1].date - s.date).days <= WINDOW_DAYS][-SPARK_POINTS:],
    })
    if detail:
        index = {id(s): i for i, seg in enumerate(segments) for s in seg['sessions']}
        result['sessions'] = [{
            'date': s.date.isoformat(), 'weights': s.weights_text(sets), 'reps': s.reps, 'total': s.total,
            'segment': index.get(id(s)), 'event': s.event, 'excluded': s.excluded, 'pr': s.pr,
            'volume': s.volume, 'e1rm': s.e1rm,
        } for s in sessions]
    return result
