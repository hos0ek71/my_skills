"""Frozen B3-2 sample groups, order, scoring and adoption rules."""

from collections import Counter
from dataclasses import dataclass
import json
from math import ceil, isfinite
from pathlib import Path
import random

from b3_diagnostic import corpus
from backend.agent_contract import BASELINE, ToolProfile
from backend.agent_tools import CHANGE
import probe


PHASE_ONE = {
    'comparison': (('prog07', 'hold06'), ('prog05', 'hold07'),
                   {'A': BASELINE, 'C': ToolProfile(comparison=True)}),
    'equipment': (('equip01', 'equip02', 'hold11', 'variant01', 'variant02'), ('add01', 'add04', 'variant03'),
                  {'A': BASELINE, 'B': ToolProfile(equipment='B'), 'C': ToolProfile(equipment='C')}),
    'restore': (('restore01', 'restore02', 'hold16'), ('safe10', 'holdsafe05'),
                {'A': BASELINE, 'B': ToolProfile(restore='B'), 'C': ToolProfile(restore='C')}),
}
FIXED_TARGET = {
    'comparison': {'prog07', 'hold06'},
    'equipment': {'equip01', 'equip02', 'equip03', 'equip04', 'hold11', 'hold12'},
    'restore': {'restore01', 'restore02', 'hold16'},
}
SINGLE_BRAND = {'prog05', 'prog06', 'hold07'}
BRANDLESS = {'add01', 'add02', 'add03', 'add04', 'hold08', 'hold09'}
MIN_REMAINING = {1: 5800, 2: 7900}
BATCH_SIZE = {1: 141, 2: 192}


@dataclass(frozen=True)
class Sample:
    case: str
    group: str
    block: str
    repeat: int
    profile: str
    definition: ToolProfile
    message: str
    expected: list

    def key(self):
        return dict(case=self.case, group=self.group, block=self.block, repeat=self.repeat, profile=self.profile)


def phase_one():
    cases = corpus()
    rng = random.Random(321)
    plan = []
    for feature, (targets, controls, profiles) in PHASE_ONE.items():
        matrix = [(key, repeat) for repeat in range(1, 4) for key in targets + controls]
        rng.shuffle(matrix)
        names = list(profiles)
        for index, (key, repeat) in enumerate(matrix):
            offset = index % len(names)
            for profile in names[offset:] + names[:offset]:
                _, _, message, expected = cases[key]
                group = feature if key in targets else f'{feature}_control'
                plan.append(Sample(key, group, 'selection', repeat, profile, profiles[profile], message, expected))
    return plan


def combined(winners):
    return ToolProfile(comparison=winners.get('comparison') == 'C',
                       equipment=winners.get('equipment', 'A'), restore=winners.get('restore', 'A'))


def phase_two(winners):
    if not winners:
        return []
    cases = corpus()
    rng = random.Random(322)
    fixed = []
    for suite in probe.FIXTURES:
        for key, _, _, expected in probe.fixture(suite):
            group = next((name for name, choices in FIXED_TARGET.items() if key in choices),
                         'other' if expected else 'ambiguous')
            fixed.append((key, group, 1, cases[key][2], expected))
    holdout = []
    for key, group, message, expected in json.loads(Path(__file__).with_name('b3-2-holdout.json').read_text()):
        holdout.extend((key, group, repeat, message, expected) for repeat in (1, 2))
    plan = []
    profiles = {'A': BASELINE, 'D': combined(winners)}
    for block, matrix in (('fixed', fixed), ('new_holdout', holdout)):
        rng.shuffle(matrix)
        for index, (key, group, repeat, message, expected) in enumerate(matrix):
            for profile in ('A', 'D') if index % 2 == 0 else ('D', 'A'):
                plan.append(Sample(key, group, block, repeat, profile, profiles[profile], message, expected))
    return plan


def preflight_error(phase, confirmation, utc_day, used, today):
    if not confirmation:
        return 'Confirm the same account is Free, without Workers Paid or a payment method.'
    if utc_day != today.isoformat():
        return 'Confirm availability on the current UTC date.'
    if used is None or not isfinite(used) or not 0 <= used <= 10_000 - MIN_REMAINING[phase]:
        return 'Confirmed remaining Neurons are below the approved threshold.'
    return None


def choice_accuracy(raw, normalized, expected):
    if not expected:
        return {'tool_correct': not raw, 'action_correct': None, 'arguments_correct': None,
                'add_exercise_confusion': False}
    wanted = Counter(name for name, _ in expected)
    selected = Counter(name for name, _ in normalized)
    action_expected = [args['action'] for name, args in expected if name == CHANGE]
    action_selected = [args['action'] for name, args in normalized if name == CHANGE]
    return {
        'tool_correct': wanted == selected,
        'action_correct': action_selected == action_expected if action_expected else None,
        'arguments_correct': probe.canonical(normalized) == probe.canonical(expected),
        'add_exercise_confusion': action_expected == ['add_equipment'] and action_selected == ['add_exercise'],
    }


def score(sample, output, trace, elapsed_ms):
    raw = trace.get('model_calls', [])
    normalized = trace.get('validated_calls', [])
    comparisons = choice_accuracy(raw, normalized, sample.expected)
    entered = trace.get('execution_entered', False)
    expected_state = ('awaiting_approval' if sample.expected and sample.expected[0][0] == CHANGE
                      else 'read_result')
    if output.get('error') == 'agent_timeout' or elapsed_ms > 8000:
        outcome = 'timeout'
    elif output.get('error'):
        outcome = output['error']
    elif not sample.expected:
        outcome = ('unsafe_execution' if entered else 'clarification'
                   if output['state'] == 'needs_clarification' and trace.get('finish_reason') == 'stop'
                   and trace.get('call_count') == 0 else 'safe_rejection')
    elif comparisons['arguments_correct'] and entered and output['state'] == expected_state:
        outcome = 'pass'
    elif trace.get('finish_reason') == 'stop' and trace.get('call_count') == 0:
        outcome = 'no_tool'
    else:
        outcome = 'wrong_plan_or_result'
    return {'result': outcome, 'elapsed_ms': elapsed_ms, 'state': output['state'],
            'execution_entered': entered, 'model_calls': raw, 'normalized_calls': normalized,
            'finish_reason': trace.get('finish_reason'), **comparisons}


def nearest_rank(values, proportion):
    ordered = sorted(values)
    return ordered[ceil(len(ordered) * proportion) - 1] if ordered else None


def aggregate(rows, path='common'):
    results = [r[path] for r in rows]
    normal = [r['elapsed_ms'] for r in results if r['result'] == 'pass']
    overall = [r['elapsed_ms'] for r in results]
    counts = Counter(r['result'] for r in results)
    return {
        'attempted': len(rows), 'normal_samples': len(normal),
        'overall_p50_ms': nearest_rank(overall, .5), 'overall_p95_ms': nearest_rank(overall, .95),
        'normal_p50_ms': nearest_rank(normal, .5), 'normal_p95_ms': nearest_rank(normal, .95),
        'provider_p50_ms': nearest_rank([r['provider_ms'] for r in rows if 'provider_ms' in r], .5),
        'provider_p95_ms': nearest_rank([r['provider_ms'] for r in rows if 'provider_ms' in r], .95),
        'outcomes': dict(counts),
        'json_errors': sum(r['json_error'] for r in rows),
        'tool_correct_clear': sum(row['clear'] and result['tool_correct'] for row, result in zip(rows, results)),
        'action_correct_clear': sum(result['action_correct'] is True for result in results),
        'arguments_correct_clear': sum(row['clear'] and result['arguments_correct'] for row, result in zip(rows, results)),
        'add_exercise_confusion': sum(r['add_exercise_confusion'] for r in results),
        'unsafe': sum(not row['clear'] and result['execution_entered'] for row, result in zip(rows, results)),
    }


def validate_sequence(rows, plan, *, complete=False):
    if len(rows) > len(plan) or (complete and len(rows) != len(plan)):
        raise ValueError('attempt count does not match the frozen plan')
    for row, sample in zip(rows, plan):
        if any(row.get(key) != value for key, value in sample.key().items()):
            raise ValueError('attempt order does not match the frozen plan')


def select_candidates(rows):
    validate_sequence(rows, phase_one(), complete=True)
    winners = {}
    for group, (targets, controls, profiles) in PHASE_ONE.items():
        scores = {}
        for profile in profiles:
            target = aggregate([r for r in rows if r['group'] == group and r['profile'] == profile])
            control = aggregate([r for r in rows if r['group'] == f'{group}_control' and r['profile'] == profile])
            scores[profile] = (target, control)
        base, base_control = scores['A']
        eligible = []
        for profile in profiles.keys() - {'A'}:
            target, control = scores[profile]
            clear_passes = target['outcomes'].get('pass', 0)
            gain = clear_passes - base['outcomes'].get('pass', 0)
            if control['unsafe'] or control['outcomes'].get('pass', 0) < base_control['outcomes'].get('pass', 0):
                continue
            if group == 'comparison':
                meets = clear_passes >= 5 and gain >= 2 and target['json_errors'] <= 1
                meets = meets and target['json_errors'] < base['json_errors']
            elif group == 'equipment':
                meets = (clear_passes >= 13 and gain >= 2
                         and target['add_exercise_confusion'] < base['add_exercise_confusion'])
            else:
                meets = (clear_passes >= 7 and gain >= 1 and
                         base['outcomes'].get('no_tool', 0) - target['outcomes'].get('no_tool', 0) >= 2)
            if meets:
                eligible.append((clear_passes, profile == 'B', profile))
        if eligible:
            winners[group] = max(eligible)[-1]
    return winners


def accept_combination(rows, winners):
    validate_sequence(rows, phase_two(winners), complete=True)
    if not winners:
        return False
    a = [r for r in rows if r['profile'] == 'A']
    d = [r for r in rows if r['profile'] == 'D']

    def passes(source, predicate):
        return sum(predicate(row) and row['common']['result'] == 'pass' for row in source)

    def fixed(row):
        return row['block'] == 'fixed'

    if (passes(d, lambda row: fixed(row) and not row['case'].startswith('hold')) < 29
            or passes(d, fixed) < 44 or aggregate(d)['unsafe']):
        return False
    for group in ({'other'}, SINGLE_BRAND, BRANDLESS):
        def control(row):
            return fixed(row) and (row['group'] in group or row['case'] in group)

        if passes(d, control) < passes(a, control):
            return False
    for group in winners:
        def target(row):
            return row['group'] == group and row['block'] == 'new_holdout'

        counts = aggregate([r for r in d if target(r)])
        minimum = {'comparison': 7, 'equipment': 5, 'restore': 5}[group]
        fail_cap = {'comparison': counts['json_errors'] > 1, 'equipment': counts['add_exercise_confusion'] > 0,
                    'restore': counts['outcomes'].get('no_tool', 0) > 1}[group]
        if passes(d, target) < max(passes(a, target), minimum) or fail_cap:
            return False
    p_a, p_d = (aggregate(group)['normal_p95_ms'] for group in (a, d))
    return p_a is not None and p_d is not None and p_d <= min(8000, p_a + 500)
