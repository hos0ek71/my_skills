"""The six review axes are computed from confirmed, comparable workout records."""

from copy import deepcopy
from datetime import date, timedelta

from backend.routine_review_analysis import analyze


TODAY = date(2026, 12, 9)  # Wednesday; the current partial week begins December 7.


def exercise(name, sets=3, low=8, high=12, rest=90):
    return {'name': name, 'sets': sets, 'reps_min': low, 'reps_max': high,
            'rest_seconds': rest}


def snapshot(records=()):
    return {'today': TODAY.isoformat(), 'base_version': 3, 'routine': 'PUSH',
            'routines': [
                {'id': 'PUSH', 'exercises': [exercise('OHP'), exercise('벤치프레스')]},
                {'id': 'PULL', 'exercises': [exercise('풀업')]},
            ], 'records': list(records)}


def record(day, name='벤치프레스', reps=(10, 10, 10), weight=50, routine='PUSH', **ids):
    return {'date': day.isoformat(), 'routine': routine, 'exercise': name,
            'record': {'weights': [weight] * len(reps), 'reps': list(reps), 'unit': 'kg'}, **ids}


PROFILE = {'goal': 'hypertrophy', 'priority': 'chest', 'weekly_plan': ['PUSH', 'PULL', 'PUSH']}


def by_axis(report):
    axes = {item['axis']: item for item in report['axes']}
    assert len(report['axes']) == len(axes) == 6
    return axes


def test_muscle_sets_days_periods_and_program_scope():
    day = date(2026, 12, 1)
    bench = record(day)
    second_machine = record(day, '체스트프레스', reps=(9, 8))
    chin = record(day + timedelta(days=1), '풀업', routine='PULL')
    prior = record(date(2026, 11, 1), reps=(8, 8))
    partial_week = record(date(2026, 12, 7), reps=(8,))
    source = snapshot([bench, second_machine, chin, prior, partial_week])
    before = deepcopy(source)
    report = analyze(source, PROFILE)
    assert source == before
    axes = by_axis(report)
    volume = axes['volume']['metrics']
    freq = axes['frequency']['metrics']
    assert volume['recent']['direct_sets']['chest'] == 5
    assert volume['recent']['assisting_sets']['arms'] == 8
    assert volume['recent']['direct_sets']['back'] == 3
    assert volume['previous']['direct_sets']['chest'] == 2
    assert volume['current_week']['direct_sets']['chest'] == 1
    assert volume['planned_weekly']['direct_sets']['chest'] == 6
    assert freq['recent']['days_by_muscle']['chest'] == 1
    assert freq['recent']['days_by_muscle']['arms'] == 2
    assert freq['planned_weekly']['chest'] == 2
    assert volume['recent']['start'] == '2026-11-09'
    assert volume['recent']['end'] == '2026-12-06'
    assert report['source'] == 'local'


def test_priority_order_is_an_option_not_a_claim_about_actual_order():
    source = snapshot()
    report = analyze(source, PROFILE)
    candidates = report['candidates']
    moves = [c for c in candidates if c['kind'] == 'position']
    assert len(moves) == 1
    move = moves[0]
    assert (move['exercise'], move['before'], move['after']) == ('벤치프레스', 2, 1)
    assert '우선' in move['reason']
    evidence = {e['id'] for a in report['axes'] for e in a['evidence']}
    assert set(move['evidence_ids']).issubset(evidence) and move['evidence_ids']
    assert all(c['exercise'] != '풀업' for c in candidates)
    assert analyze(source, dict(PROFILE, priority='balanced'))['candidates'] == []
    assert any('순서' in x for x in report['uncertain'])
    assert analyze(source, PROFILE) == report


def test_unknown_exercises_and_unknown_weekly_plan_remain_unknown():
    source = snapshot([record(date(2026, 12, 1), '개인운동 벤치프레스', reps=(8, 8))])
    source['routines'][0]['exercises'] = [exercise('개인운동 벤치프레스')]
    report = analyze(source, dict(PROFILE, weekly_plan=[]))
    axes = by_axis(report)
    assert axes['composition']['metrics']['unmapped'] == ['개인운동 벤치프레스']
    assert axes['volume']['metrics']['planned_weekly'] is None
    assert axes['frequency']['metrics']['planned_weekly'] is None
    assert axes['volume']['metrics']['recent']['unmapped_sets'] == 2
    assert axes['balance']['status'] == 'insufficient'
    assert report['candidates'] == []


def test_equipment_progress_is_isolated_and_ineligible_history_stays_out_of_recommendations():
    day = date(2026, 11, 1)
    rows = []
    for i in range(6):
        rows.extend([record(day + timedelta(days=7*i), '하이로우', reps=(8+i, 8, 8),
                            slot_id='row', equipment_id='one'),
                     record(day + timedelta(days=7*i), '하이로우', reps=(12-i, 8, 8),
                            weight=70, slot_id='row', equipment_id='two')])
    rows.append(record(date(2026, 12, 8), '하이로우', reps=(4, 4), weight=None))
    source = snapshot(rows)
    source['routines'][0]['exercises'] = [dict(exercise('하이로우'), slot_id='row',
                                                legacy_name='하이로우',
                                                equipment_options=[{'id': 'one', 'label': 'A'},
                                                                   {'id': 'two', 'label': 'B'}])]
    report = analyze(source, dict(PROFILE, priority='back'))
    tracks = by_axis(report)['progression']['metrics']['series']
    active = {t['equipment_id']: t for t in tracks}
    assert active['one']['status'] == 'up'
    assert active['two']['status'] == 'down'
    assert all(t['samples'] == 6 for t in tracks)
    # One goal applies to both options. Opposite trends cannot justify a shared target change.
    assert report['candidates'] == []


def test_progression_and_target_use_observed_work_and_frozen_reference_not_past_prescriptions():
    start = date(2026, 11, 1)
    rows = [record(start + timedelta(days=7*i), reps=(12, 12, 12)) for i in range(6)]
    source = snapshot(rows)
    report = analyze(source, PROFILE)
    axis = by_axis(report)['targets']
    assert '현재' in axis['summary']
    assert any(c['kind'] in ('reps', 'sets') and c['exercise'] == '벤치프레스'
               for c in report['candidates'])
    # The very same data should not urge more work when maintaining is the stated goal.
    maintained = analyze(source, dict(PROFILE, goal='maintenance'))
    assert not any(c['kind'] in ('reps', 'sets') for c in maintained['candidates'])
    assert any('벤치프레스' in x for x in maintained['keep'])


def test_drive_import_is_volume_evidence_but_not_proof_of_selected_routine():
    start = date(2026, 11, 1)
    imported = [record(start + timedelta(days=7*i), reps=(12, 12, 12)) for i in range(6)]
    for row in imported:
        # Legacy spreadsheets put their free-form body label into routine, even when
        # that label happens to match a current routine ID.
        row['record']['source'] = 'drive-import'
    source = snapshot(imported)
    report = analyze(source, dict(PROFILE, priority='balanced'))
    axes = by_axis(report)
    assert axes['volume']['metrics']['recent']['direct_sets']['chest'] == 12
    assert axes['progression']['metrics']['series'] == []
    assert report['candidates'] == []
    assert any('이관' in text for text in report['uncertain'])


def test_observed_decline_can_suggest_planned_rest_but_never_infer_actual_rest():
    start = date(2026, 11, 1)
    rows = [record(start + timedelta(days=7*i), reps=(n, n, n))
            for i, n in enumerate([12, 12, 12, 12, 9, 8])]
    report = analyze(snapshot(rows), dict(PROFILE, goal='strength', priority='balanced'))
    [change] = report['candidates']
    assert (change['kind'], change['before'], change['after']) == ('rest_seconds', 90, 105)
    assert '실제 휴식' in change['reason']


def test_observed_extra_work_can_change_set_count_without_recommending_fictitious_reps():
    start = date(2026, 11, 1)
    rows = [record(start + timedelta(days=7*i), reps=(12, 12, 12, 10)) for i in range(6)]
    report = analyze(snapshot(rows), dict(PROFILE, priority='balanced'))
    [change] = report['candidates']
    assert (change['kind'], change['before'], change['after']) == ('sets', 3, 4)


def test_does_not_offer_current_target_changes_from_old_version_or_unknown_units():
    start = date(2026, 11, 1)
    old = [record(start + timedelta(days=7*i), reps=(12, 12, 12), routine_version=2) for i in range(6)]
    profile = dict(PROFILE, priority='balanced')
    assert analyze(snapshot(old), profile)['candidates'] == []
    current = [record(start + timedelta(days=7*i), reps=(12, 12, 12)) for i in range(6)]
    for row in current:
        row['record']['unit'] = ''
    assert analyze(snapshot(current), profile)['candidates'] == []


def test_local_graph_never_sends_input_if_tracing_enabled_in_environment(monkeypatch):
    import socket

    # Use a loopback address to identify accidental connection attempts. The socket
    # guard keeps the test and the graph under test fully offline.
    attempted = []
    def connection_attempt(*args, **kwargs):
        attempted.append(True)
        raise AssertionError('local analysis attempted a network connection')
    monkeypatch.setenv('LANGSMITH_TRACING', 'true')
    monkeypatch.setenv('LANGSMITH_ENDPOINT', 'http://127.0.0.1:1')
    monkeypatch.setattr(socket.socket, 'connect', connection_attempt)
    assert analyze(snapshot(), PROFILE)['source'] == 'local'
    assert attempted == []


def test_program_advice_reports_evidenced_overlap_and_schedule_gap_as_options():
    monday = date(2026, 11, 9)
    source = snapshot([record(monday + timedelta(weeks=i)) for i in range(4)])
    source['routines'][0]['exercises'].append(exercise('체스트프레스'))
    report = analyze(source, PROFILE)
    assert any('가슴 밀기' in line for line in report['advice'])
    assert any('4주' in line and '배치' in line for line in report['advice'])
    assert any('주간' in e['text'] for e in by_axis(report)['frequency']['evidence'])
    assert all(not ('삭제' in c['kind'] or '교체' in c['kind']) for c in report['candidates'])


def test_absence_of_usable_target_history_does_not_imply_maintain():
    start = date(2026, 11, 1)
    source = snapshot([record(start + timedelta(days=7*i), reps=(10+i, 10, 10), weight=None)
                       for i in range(6)])
    report = analyze(source, dict(PROFILE, priority='balanced'))
    assert report['keep'] == []
    assert by_axis(report)['targets']['status'] == 'insufficient'


def test_graph_joins_once_after_all_six_nodes_independent_of_completion_order(monkeypatch):
    from collections import Counter
    from functools import wraps
    from threading import Event

    import backend.routine_review_analysis as review

    # Force two independent branches to complete in a chosen order on each invocation.
    source = snapshot([record(date(2026, 12, 1))])
    reference = analyze(source, PROFILE)
    originals = {name: getattr(review, name) for name in (*review.AXES, 'assemble')}
    try:
        for slow, fast in [('composition', 'volume'), ('volume', 'composition')]:
            finished = Counter()
            event = Event()
            def wrap(name, fn):
                @wraps(fn)
                def traced(state):
                    if name == slow:
                        assert event.wait(3)
                    if name == 'assemble':
                        assert all(finished[axis] == 1 for axis in review.AXES)
                    result = fn(state)
                    finished[name] += 1
                    if name == fast:
                        event.set()
                    return result
                return traced
            for name, fn in originals.items():
                monkeypatch.setattr(review, name, wrap(name, fn))
            review._graph.cache_clear()
            assert analyze(source, PROFILE) == reference
            assert finished['assemble'] == 1
    finally:
        review._graph.cache_clear()


def test_report_identifies_historical_targets_missing_only_for_compared_exercises():
    start = date(2026, 11, 1)
    rows = [row for i in range(6) for row in (
        record(start + timedelta(days=7*i), reps=(12, 12, 12)),
        record(start + timedelta(days=7*i), 'OHP', routine_version=3))]
    source = snapshot(rows)
    report = analyze(source, PROFILE)
    notes = [line for line in report['uncertain'] if '당시 목표' in line]
    assert len(notes) == 1 and '벤치프레스' in notes[0] and 'OHP' not in notes[0]
    assert '현재 목표' in notes[0] and '확인할 수 없' in notes[0]
    assert any(c['kind'] == 'reps' and c['exercise'] == '벤치프레스' for c in report['candidates'])

    for row in source['records']:
        row['routine_version'] = source['base_version']
    assert not any('당시 목표' in line for line in analyze(source, PROFILE)['uncertain'])


def test_planned_sessions_are_not_observed_dates():
    monday = TODAY - timedelta(days=TODAY.weekday() + 28)
    rows = [record(monday + timedelta(weeks=i), equipment_id=machine)
            for i in range(4) for machine in ('first', 'second')]
    rows.append(record(monday, '체스트프레스', reps=(8, 9)))
    source = snapshot(rows)
    source['routines'][1]['exercises'].append(exercise('체스트프레스'))
    profile = dict(PROFILE, weekly_plan=['PUSH', 'PULL'])
    report = analyze(source, profile)
    frequency = by_axis(report)['frequency']
    assert frequency['metrics']['recent']['days_by_muscle']['chest'] == 4
    assert by_axis(report)['volume']['metrics']['planned_weekly']['direct_sets']['chest'] == 6
    assert '주 2일' not in str(report['advice'])
    assert frequency['metrics']['planned_sessions_by_muscle']['chest'] == 2
    assert '세션' in str(frequency['evidence'])
    unplanned = by_axis(analyze(source, dict(profile, weekly_plan=[])))['frequency']['metrics']
    assert unplanned['recent']['days_by_muscle']['chest'] == 4
    assert unplanned['planned_sessions_by_muscle'] is None


def test_coverage_includes_every_configured_exercise_and_machine():
    source = snapshot([record(TODAY - timedelta(days=d), reps=(12, 12, 12)) for d in (22,18,14,10,6,2)])
    source['routines'][0]['exercises'].append(exercise('체스트프레스'))
    profile = dict(PROFILE, priority='balanced')
    report = analyze(source, profile)
    progression = by_axis(report)['progression']
    assert '3개 중 1개' in progression['summary']
    assert all(any(name in line and '기록 없음' in line for line in report['uncertain'])
               for name in ('OHP', '체스트프레스'))
    assert [c['exercise'] for c in report['candidates']] == ['벤치프레스']
    empty = analyze(dict(source, records=[]), profile)
    assert '3개 중 0개' in by_axis(empty)['progression']['summary']
    assert not empty['keep'] and not empty['candidates']

    bench = source['routines'][0]['exercises'][1]
    bench.update(slot_id='bench', equipment_options=[{'id':'a','label':'기구 A'}, {'id':'b','label':'기구 B'}])
    for row in source['records']:
        row.update(slot_id='bench', equipment_id='a')
    partial = analyze(source, profile)
    assert '4개 중 1개' in by_axis(partial)['progression']['summary']
    assert any('기구 B' in line and '기록 없음' in line for line in partial['uncertain'])
    assert not partial['candidates'] and not partial['keep']


def test_priority_scope_incomplete_and_unknown_weekly_plan():
    profile = dict(PROFILE, priority='back', weekly_plan=['PUSH'])
    source = snapshot()
    def evidence(plan):
        return ' '.join(e['text'] for e in by_axis(analyze(source, plan))['composition']['evidence'])
    assert '등' in evidence(profile) and '없습니다' in evidence(profile)
    source['routines'][0]['exercises'].append(exercise('합성 미분류'))
    assert '확정할 수 없' in evidence(profile)
    assert '주간 구성' in evidence(dict(profile, weekly_plan=[]))
    assert '확정할 수 없' in evidence(dict(profile, weekly_plan=[]))


def test_progress_window_boundary_is_relative_to_last_session():
    # 43, 42, and 41 days before the latest entry, then regular intervening sessions.
    ages = [63, 62, 61, 48, 40, 30, 20]
    source = snapshot([record(TODAY - timedelta(days=age)) for age in ages])
    series = by_axis(analyze(source, PROFILE))['progression']['metrics']['series']
    assert series[0]['comparable_samples'] == 6


def test_missing_or_incomparable_neighbor_does_not_suppress_supported_target():
    rows = [record(TODAY - timedelta(days=d), reps=(12,12,12)) for d in (16,12,8,4,1)]
    rows.append(record(TODAY, 'OHP', reps=(9,), weight=None))
    report = analyze(snapshot(rows), dict(PROFILE, priority='balanced'))
    assert [c['exercise'] for c in report['candidates']] == ['벤치프레스']
    assert any('OHP' in line and '비교 불가' in line for line in report['uncertain'])


def test_overlap_advice_follows_the_planned_routine():
    source = snapshot()
    source['routines'][0]['exercises'].append(exercise('체스트프레스'))
    source['routines'][1]['exercises'].append(exercise('랫풀다운'))
    report = analyze(source, dict(PROFILE, weekly_plan=['PULL']))
    assert not any('가슴 밀기' in line for line in report['advice'])
    assert any('PULL' in line and '수직 당기기' in line for line in report['advice'])


def test_known_single_sample_and_unknown_weight_scale_have_distinct_reasons():
    known = record(TODAY)
    unknown = record(TODAY, 'OHP')
    unknown['record']['unit'] = ''
    report = analyze(snapshot([known, unknown]), PROFILE)
    coverage = by_axis(report)['progression']['metrics']['coverage']
    statuses = {entry['exercise']: entry['status'] for entry in coverage}
    assert statuses == {'벤치프레스': 'insufficient', 'OHP': 'not_comparable'}
    assert any('OHP' in line and '단위' in line for line in report['uncertain'])


def test_record_from_other_routine_version_is_distinct_from_no_record():
    source = snapshot([record(TODAY, routine_version=1)])
    report = analyze(source, PROFILE)
    coverage = by_axis(report)['progression']['metrics']['coverage']
    statuses = {entry['exercise']: entry['status'] for entry in coverage}
    assert statuses == {'벤치프레스': 'not_comparable', 'OHP': 'none'}
