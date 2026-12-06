"""Account-local, evidence-based routine review. Graph nodes only see the supplied snapshot."""

from collections import defaultdict
from datetime import date
from functools import lru_cache

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from typing_extensions import TypedDict

from . import routine_review_metrics as metrics


AXES = ('composition', 'volume', 'frequency', 'progression', 'targets', 'balance')
TITLES = dict(zip(AXES, ('종목 구성', '운동 볼륨', '운동 빈도', '점진적 과부하', '운동 목표', '루틴 균형')))
GOALS = {'hypertrophy': '근비대', 'strength': '근력', 'maintenance': '유지'}
USABLE = {'up', 'hold', 'down', 'stall', 'adapting', 'weight_up'}


class ReviewState(TypedDict, total=False):
    snapshot: dict
    profile: dict
    routines: dict
    selected: dict
    records: list
    periods: dict
    planned: dict | None
    composition: dict
    volume: dict
    frequency: dict
    progression: dict
    targets: dict
    balance: dict
    report: dict


def axis(name, status, summary, evidence_lines, values):
    evidence = [{'id': f'{name}-{i}', 'text': line} for i, line in enumerate(evidence_lines, 1)]
    return {name: {'axis': name, 'title': TITLES[name], 'status': status, 'summary': summary,
                   'evidence_ids': [e['id'] for e in evidence], 'evidence': evidence, 'metrics': values}}


def prepare(state):
    source = state['snapshot']
    routines = {r['id']: r for r in source['routines']}
    today = date.fromisoformat(source['today'])
    windows = metrics.windows(today)
    records = [row for row in source['records'] if row['date'] <= today.isoformat()
               and row.get('record', {}).get('reps')]
    periods = {key: metrics.count_period(records, begin, end) for key, (begin, end) in windows.items()}
    planned = metrics.weekly_plan(routines, state['profile'].get('weekly_plan', []))
    return {'routines': routines, 'selected': routines[source['routine']], 'records': records,
            'periods': periods, 'planned': planned}


def composition(state):
    schedule = state['profile'].get('weekly_plan', [])
    routines = state['routines']
    configured = {rid: routines[rid] for rid in dict.fromkeys(schedule)} if schedule else routines
    mapped, patterns, unmapped, overlaps = metrics.composition_counts(configured)
    total = sum(len(r['exercises']) for r in configured.values())
    scope = '주간 계획에 포함된 루틴' if schedule else '저장된 루틴'
    summary = f'{scope} {total}개 종목 자리 중 {mapped}개의 주동근과 동작을 확인했습니다.'
    lines = [summary]
    if unmapped:
        lines.append('분류가 필요한 종목: ' + ', '.join(unmapped))
    for routine_id, repeated in overlaps.items():
        lines.append(f"{routine_id}에서 같은 동작 유형이 반복됩니다. 역할을 비교할 후보: " + ', '.join(repeated))
    priority = state['profile']['priority']
    program_groups = {g[0] for r in configured.values() for ex in r['exercises']
                      if (g := metrics.movement(ex['name']))}
    if not schedule:
        lines.append('계획 미입력으로 실제 주간 구성과 우선 부위 충족 여부는 확정할 수 없습니다.')
    elif priority != 'balanced':
        label = metrics.MUSCLES[priority]
        if priority in program_groups:
            lines.append(f'주간 계획에는 {label} 직접 운동이 포함되어 있습니다.')
        elif unmapped:
            lines.append(f'분류된 종목에서 {label} 직접 운동이 확인되지 않았습니다. 미분류 종목의 역할은 확정할 수 없습니다.')
        else:
            lines.append(f'주간 계획에는 우선 부위 {label}의 직접 운동이 없습니다.')
    return axis('composition', 'ok' if mapped else 'insufficient', summary, lines,
                {'mapped': mapped, 'total': total, 'unmapped': unmapped,
                 'patterns': patterns, 'overlaps_by_routine': overlaps,
                 'repeated_in_routine': overlaps.get(state['selected']['id'], [])})


def volume(state):
    values = {}
    lines = []
    for key in ('recent', 'previous', 'current_week'):
        period = state['periods'][key]
        values[key] = {field: period[field] for field in
                       ('start', 'end', 'direct_sets', 'assisting_sets', 'unmapped_sets', 'recorded_days')}
        values[key]['weeks'] = [
            {field: week[field] for field in ('start', 'direct_sets', 'assisting_sets')}
            for week in period['weeks']]
        parts = [f'{label} 직접 {period["direct_sets"][m]}·보조 {period["assisting_sets"][m]}세트'
                 for m, label in metrics.MUSCLES.items() if period['direct_sets'][m] or period['assisting_sets'][m]]
        lines.append(f'{period["start"]}~{period["end"]} 기록 {period["recorded_days"]}일 · '
                     + (', '.join(parts) or '분류된 세트 없음')
                     + f' · 미분류 {period["unmapped_sets"]}세트')
    planned = state['planned']
    values['planned_weekly'] = None if planned is None else {
        'direct_sets': planned['direct_sets'], 'assisting_sets': planned['assisting_sets']}
    if planned:
        parts = [f'{label} {planned["direct_sets"][m]}세트' for m, label in metrics.MUSCLES.items()
                 if planned['direct_sets'][m]]
        lines.append('현재 주간 배치의 직접 세트: ' + (', '.join(parts) or '분류된 종목 없음'))
    count = sum(values['recent']['direct_sets'].values())
    summary = f'최근 완료한 4주에 기록된 직접 세트는 {count}세트입니다. 보조 참여는 따로 집계했습니다.'
    return axis('volume', 'ok' if count else 'insufficient', summary, lines, values)


def frequency(state):
    values = {}
    lines = []
    for key in ('recent', 'previous', 'current_week'):
        p = state['periods'][key]
        values[key] = {field: p[field] for field in
                       ('start', 'end', 'recorded_days', 'days_by_muscle', 'direct_days_by_muscle', 'intervals_days')}
        values[key]['weeks'] = [{field: week[field] for field in ('start', 'days_by_muscle')} for week in p['weeks']]
        details = ', '.join(f'{metrics.MUSCLES[m]} {n}일' for m, n in p['days_by_muscle'].items() if n)
        lines.append(f'{p["start"]}~{p["end"]} · 직접 또는 보조로 참여한 날짜: {details or "확인할 기록 없음"}')
    planned = state['planned']
    sessions = planned['sessions_by_muscle'] if planned else None
    values['planned_weekly'] = sessions
    values['planned_sessions_by_muscle'] = sessions
    if not planned:
        lines.append('주간 계획이 없어 계획 세션 횟수는 판단을 보류합니다.')
    else:
        details = ', '.join(f'{metrics.MUSCLES[m]} {n}회' for m, n in sessions.items() if n)
        lines.append('입력한 주간 계획의 부위별 세션 횟수: ' + (details or '분류된 종목 없음'))
    observed = values['recent']['recorded_days']
    summary = f'최근 완료한 4주 중 {observed}일의 운동 기록을 확인했습니다. 기록 없는 날의 수행 여부는 알 수 없습니다.'
    return axis('frequency', 'ok' if observed else 'insufficient', summary, lines, values)


def progression(state):
    rows = []
    coverage = []
    texts = []
    ignored = 0
    source = state['snapshot']
    for ex in state['selected']['exercises']:
        series, omitted, unassignable = metrics.tracks(ex, source['routine'], state['records'],
                                         date.fromisoformat(source['today']), source['base_version'])
        ignored += sum(omitted.values()) + unassignable
        for item in series:
            name = ex['name'] + (f' ({item["equipment"]})' if item['equipment'] else '')
            item['evidence_id'] = f'progression-{len(texts) + 1}'
            texts.append(f'{name} · {item["last_date"]}까지 {item["samples"]}회 기록, '
                         f'{item["window_start"]}~{item["last_date"]} 같은 조건 {item["comparable_samples"]}회 '
                         f'(목표 {ex["sets"]}세트, {item["last_load"]}). {item["label"]}. {item["detail"]}')
            rows.append(item)
        options = ex.get('equipment_options') or [{'id': None, 'label': None}]
        for opt in options:
            tracks = [s for s in series if s['equipment_id'] == opt['id']]
            label = ex['name'] + (f" ({opt['label']})" if opt['label'] else '')
            if not tracks and omitted[opt['id']]:
                status, reason = 'not_comparable', '비교 불가 · 현재 루틴 버전 또는 수행 출처를 연결할 수 없음'
            elif not tracks:
                status, reason = 'none', '분석에 사용할 기록 없음'
            elif usable_target_series(tracks):
                status, reason = 'comparable', '비교 가능'
            elif any(t['unit_class'] == 'unspecified' for t in tracks):
                status, reason = 'not_comparable', '비교 불가 · 중량 단위 미확인'
            elif all(t['status'] == 'collecting' for t in tracks):
                status, reason = 'insufficient', '같은 조건의 표본 부족'
            else:
                status, reason = 'not_comparable', '비교 불가 · ' + metrics_text(tracks)
            line = f'{label} · {reason}'
            if status != 'comparable':
                line += ' · ' + ('기구 간 공유 목표 판단 보류' if len(options) > 1 else '수행 목표 판단 보류')
                texts.append(line)
            coverage.append({'exercise': ex['name'], 'equipment_id': opt['id'], 'status': status, 'reason': line})
    if ignored:
        texts.append(f'기구·이관 출처·루틴 버전을 현재 대상에 연결할 수 없는 기록 {ignored}개를 추세에서 분리했습니다.')
    usable = sum(target['status'] == 'comparable' for target in coverage)
    summary = f'선택한 루틴의 종목·기구 조합 {len(coverage)}개 중 {usable}개에서 비교 가능한 수행 상태를 확인했습니다.'
    return axis('progression', 'ok' if usable else 'insufficient', summary, texts or [summary],
                {'series': rows, 'coverage': coverage, 'excluded_records': ignored})


def usable_target_series(series):
    return bool(series) and all(s['status'] in USABLE and s['kind'] in ('weighted', 'bodyweight')
                                and s['unit_class'] != 'unspecified' for s in series)


def target_change(ex, series, goal):
    """Propose a small editable change only when the same observation supports every option."""
    if not usable_target_series(series) or any(s['comparable_samples'] < 4 for s in series):
        return None
    if all(s['status'] in ('hold', 'up', 'stall') and s['three_at_top'] for s in series):
        if goal == 'hypertrophy' and all(s['three_extra'] for s in series) and ex['sets'] < 5:
            return 'sets', ex['sets'], ex['sets'] + 1, '최근 비교 3회 모두 현재 상단을 채우고 추가 세트도 기록했습니다. 실제 구성에 계획을 맞춰볼 수 있습니다.'
        if goal == 'hypertrophy' and ex['reps_max'] < 100:
            low, high = ex['reps_min'], ex['reps_max']
            return 'reps', [low, high], [low, high + 1], '최근 비교 3회 모두 현재 반복 범위 상단을 채웠습니다. 같은 중량에서 상단을 1회 넓혀볼 수 있습니다.'
    if goal == 'strength' and all(s['status'] == 'down' for s in series) and ex['rest_seconds'] < 600:
        rest = ex['rest_seconds']
        return 'rest_seconds', rest, min(600, rest + 15), '같은 조건에서 수행 감소가 반복됐습니다. 계획 휴식을 조금 늘려 비교할 선택지입니다. 실제 휴식은 확인되지 않았습니다.'
    return None


def targets(state):
    goal = state['profile']['goal']
    tracks = defaultdict(list)
    for item in state['progression']['metrics']['series']:
        tracks[item['exercise']].append(item)
    proposals, keep, lines = [], [], []
    comparable = False
    for ex in state['selected']['exercises']:
        name = ex['name']
        series = tracks[name]
        lines.append(f'{name} · 현재 {ex["sets"]}세트, {ex["reps_min"]}~{ex["reps_max"]}회, 계획 휴식 {ex["rest_seconds"]}초.')
        # A shared exercise prescription affects all configured equipment. An unobserved
        # option provides no basis for changing that prescription.
        expected = {o['id'] for o in ex.get('equipment_options', ())}
        all_options = not expected or expected == {s['equipment_id'] for s in series}
        eligible = all_options and usable_target_series(series)
        comparable = comparable or eligible
        change = target_change(ex, series, goal) if eligible else None
        if change:
            kind, old, new, reason = change
            proposals.append({'exercise': name, 'kind': kind, 'before': old, 'after': new,
                              'reason': reason, 'evidence_ids': [f'targets-{len(lines)}',
                                                                 *(s['evidence_id'] for s in series)]})
        elif eligible and all(s['status'] in ('up', 'hold', 'weight_up', 'adapting')
                            or (goal == 'maintenance' and s['status'] == 'stall') for s in series):
            keep.append(f'{name} · {metrics_text(series)}. 현재 목표를 유지하고 다음 기록을 비교하세요.')
    summary = f'{GOALS[goal]} 목표를 기준으로 현재 설정과 수행 기록을 대조해 수치 변경 후보 {len(proposals)}개를 찾았습니다.'
    result = axis('targets', 'ok' if comparable else 'insufficient', summary,
                  lines or ['선택한 루틴에 설정된 종목이 없습니다.'], {})
    result['targets']['proposals'] = proposals
    result['targets']['keep'] = keep
    return result


def metrics_text(series):
    return ', '.join(dict.fromkeys(s['label'] for s in series))


def balance(state):
    volume_recent = state['volume']['metrics']['recent']
    direct = volume_recent['direct_sets']
    frequency_recent = state['frequency']['metrics']['recent']['days_by_muscle']
    total = sum(direct.values())
    priority = state['profile']['priority']
    summary = '부위별 배분을 비교할 분류된 수행 기록이 충분하지 않습니다.'
    if total and priority != 'balanced':
        summary = (f'최근 기록된 직접 {total}세트 중 우선 부위인 {metrics.MUSCLES[priority]}은 '
                   f'{direct[priority]}세트이며, 보조를 포함해 {frequency_recent[priority]}일 참여했습니다.')
    elif total:
        leaders = ', '.join(label for m, label in metrics.MUSCLES.items() if direct[m] == max(direct.values()))
        summary = f'최근 기록에서 직접 세트가 가장 많은 부위는 {leaders}입니다. 종목 역할과 주간 배치를 함께 보세요.'
    lines = [summary]
    move = None
    if priority != 'balanced':
        exercises = state['selected']['exercises']
        for index, ex in enumerate(exercises, start=1):
            group = metrics.movement(ex['name'])
            if group and group[0] == priority:
                if index > 1:
                    reason = (f'{metrics.MUSCLES[priority]}을 우선 부위로 선택했습니다. '
                              f'계획에서 첫 해당 종목을 {index}번째에서 첫 번째로 옮겨볼 수 있습니다.')
                    lines.append(f'{ex["name"]} · {reason}')
                    move = {'exercise': ex['name'], 'kind': 'position', 'before': index, 'after': 1,
                            'reason': reason, 'evidence_ids': ['balance-2']}
                break
    result = axis('balance', 'ok' if total else 'insufficient', summary, lines,
                  {'observed_direct_sets': total, 'priority': priority})
    result['balance']['move'] = move
    return result


def program_advice(state):
    composition_metrics = state['composition']['metrics']
    advice = [f'{routine}에서 {pattern} 동작이 겹칩니다. 두 종목을 유지할 목적과 기구 차이를 먼저 확인해 보세요.'
              for routine, patterns in composition_metrics['overlaps_by_routine'].items() for pattern in patterns]
    if state['planned']:
        advice.append('주간 배치는 세션 횟수이고 최근 4주 기록은 운동 날짜 수입니다. 계획 날짜가 없어 일정 부족 판단은 보류합니다.')
    return advice


def assemble(state):
    axes = [{k: v for k, v in state[name].items() if k not in ('proposals', 'keep', 'move')}
            for name in AXES]
    candidates = [*state['targets']['proposals']]
    if state['balance']['move']:
        candidates.append(state['balance']['move'])
    candidates = [dict(candidate, id=f'c{n}') for n, candidate in enumerate(candidates, 1)]
    uncertain = ['실제 수행 순서와 실제 휴식시간은 기록되지 않아 해당 요인의 영향은 판단을 보류합니다.']
    unknown_targets = sorted({track['exercise'] for track in state['progression']['metrics']['series']
                              if not track['version_known']})
    if unknown_targets:
        uncertain.append(f"{', '.join(unknown_targets)} · 루틴 버전이 없는 기록은 현재 목표와 비교했습니다. "
                         "그 기록의 수행 당시 목표는 확인할 수 없습니다.")
    if any(row['record'].get('source') == 'drive-import' for row in state['records']):
        uncertain.append('이관 기록은 종목별 수행량에만 집계했습니다. 실제 루틴 귀속이 불명확해 목표 추천에서 제외했습니다.')
    uncertain.extend(t['reason'] for t in state['progression']['metrics']['coverage']
                     if t['status'] != 'comparable')
    if not state['planned']:
        uncertain.append('주간 계획이 없어 계획 대비 판단은 보류합니다.')
    if state['composition']['metrics']['unmapped']:
        uncertain.append('분류되지 않은 종목은 해당 부위의 집계와 균형 판단에서 제외했습니다.')
    uncertain.extend(a['summary'] for a in axes if a['status'] == 'insufficient')
    report = {'source': 'local', 'axes': axes, 'candidates': candidates,
              'keep': state['targets']['keep'], 'uncertain': uncertain, 'advice': program_advice(state)}
    return {'report': report}


@lru_cache(maxsize=1)
def _graph():
    graph = StateGraph(ReviewState)
    graph.add_node('prepare', prepare)
    graph.add_edge(START, 'prepare')
    for node in (composition, volume, frequency, progression):
        name = 'analyze_' + node.__name__
        graph.add_node(name, node)
        graph.add_edge('prepare', name)
    graph.add_node('analyze_targets', targets)
    graph.add_node('analyze_balance', balance)
    graph.add_node('assemble', assemble)
    graph.add_edge('analyze_progression', 'analyze_targets')
    graph.add_edge(['analyze_composition', 'analyze_volume', 'analyze_frequency'], 'analyze_balance')
    graph.add_edge(['analyze_balance', 'analyze_targets'], 'assemble')
    graph.add_edge('assemble', END)
    return graph.compile()


def analyze(snapshot, profile):
    """Return only the local DTO; never persist or trace a graph containing personal records."""
    with tracing_context(enabled=False):
        graph = _graph()
        return graph.invoke({'snapshot': snapshot, 'profile': profile}, config={'callbacks': []})['report']
