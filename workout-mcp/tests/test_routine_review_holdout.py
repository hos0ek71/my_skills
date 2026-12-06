"""Independent synthetic recommendation cases. No provider, DB, or account data."""
from datetime import date, timedelta

from backend.routine_review_analysis import analyze


AS_OF = date(2026, 3, 18)


def exercise(name, **fields):
    return {'name': name, 'sets': 3, 'reps_min': 8, 'reps_max': 12, 'rest_seconds': 90, **fields}


def session(days_ago, name, kg, repetitions, **identity):
    return {'date': (AS_OF - timedelta(days=days_ago)).isoformat(), 'routine': 'DAY',
            'exercise': name, 'routine_version': 7, **identity,
            'record': {'unit': 'kg', 'weights': [kg] * len(repetitions), 'reps': list(repetitions)}}


def inspect(exercises, history, goal, priority):
    report = analyze({'today': AS_OF.isoformat(), 'base_version': 7, 'routine': 'DAY',
                      'routines': [{'id': 'DAY', 'exercises': exercises}], 'records': history},
                     {'goal': goal, 'priority': priority, 'weekly_plan': []})
    axes = {axis['axis']: axis for axis in report['axes']}
    assert set(axes) == {'volume', 'frequency', 'balance', 'composition', 'targets', 'progression'}
    assert report['source'] == 'local'
    evidence = {entry['id'] for axis in axes.values() for entry in axis['evidence']}
    for candidate in report['candidates']:
        assert candidate['evidence_ids'] and set(candidate['evidence_ids']) <= evidence
    return report, axes


def test_chest_priority_and_maintenance_allow_the_preferred_order_without_correcting_volume():
    # Five bench sessions in completed weeks and one this week. The larger chest share
    # matches the stated preference. Moving the bench earlier is optional; load/volume cuts
    # and prescribed target increases would have no basis.
    history = [session(days, '벤치프레스', 52, (9, 9, 9)) for days in (16, 13, 10, 7, 4, 1)]
    history.append(session(6, '스쿼트', 60, (8, 8)))
    report, axes = inspect([exercise('스쿼트'), exercise('벤치프레스')], history, 'maintenance', 'chest')
    sets = axes['volume']['metrics']['recent']['direct_sets']
    assert (sets['chest'], sets['legs']) == (15, 2)
    assert any('벤치프레스' in note for note in report['keep'])
    assert [(c['exercise'], c['kind'], c['before'], c['after']) for c in report['candidates']] == [
        ('벤치프레스', 'position', 2, 1)]
    assert '우선' in report['candidates'][0]['reason']
    assert any('실제 수행 순서' in note for note in report['uncertain'])


def test_drop_in_reps_on_first_heavier_session_is_adaptation_not_regression():
    history = [session(days, '스쿼트', 65, (12, 12, 12)) for days in (15, 11, 8, 5)]
    history.append(session(2, '스쿼트', 70, (8, 7, 7)))
    report, axes = inspect([exercise('스쿼트')], history, 'strength', 'balanced')
    track, = axes['progression']['metrics']['series']
    assert (track['status'], track['comparable_samples']) == ('adapting', 1)
    assert any('스쿼트' in note for note in report['keep'])
    assert report['candidates'] == []  # The new load does not justify changing rest or targets.


def test_strong_evidence_on_one_machine_does_not_set_the_target_for_the_other():
    row = exercise('하이로우', slot_id='row', legacy_name='하이로우',
                   equipment_options=[{'id': 'east', 'label': '동쪽 기구'}, {'id': 'west', 'label': '서쪽 기구'}])
    history = [session(days, '하이로우', 44, (12, 12, 12), slot_id='row', equipment_id='east')
               for days in (16, 13, 10, 7, 4, 1)]
    history.append(session(1, '하이로우', 25, (7, 7, 6), slot_id='row', equipment_id='west'))
    report, axes = inspect([row], history, 'hypertrophy', 'balanced')
    tracks = {s['equipment_id']: s for s in axes['progression']['metrics']['series']}
    assert {key: s['samples'] for key, s in tracks.items()} == {'east': 6, 'west': 1}
    assert tracks['west']['status'] == 'collecting'
    assert report['candidates'] == [] and report['keep'] == []


def test_old_known_record_and_current_unmapped_work_cannot_establish_current_stagnation():
    history = [session(49, '레그프레스', 80, (10, 10, 10)), session(1, '커스텀 슬라이더', 8, (6, 6))]
    report, axes = inspect([exercise('레그프레스'), exercise('커스텀 슬라이더', sets=2)], history, 'strength', 'balanced')
    volume = axes['volume']['metrics']
    assert volume['previous']['direct_sets']['legs'] == 3
    assert volume['current_week']['unmapped_sets'] == 2
    tracks = {t['exercise']: t['status'] for t in axes['progression']['metrics']['series']}
    assert tracks == {'레그프레스': 'stale', '커스텀 슬라이더': 'collecting'}
    assert axes['targets']['status'] == 'insufficient'
    assert any('분류되지 않은 종목' in note for note in report['uncertain'])
    assert report['candidates'] == [] and report['keep'] == []
