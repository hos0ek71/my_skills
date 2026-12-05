import asyncio
from collections import Counter
from datetime import date
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from b3_2_evaluator import attempt, first_day_winners, neuron_totals, read_rows, stop_reason, summary
from b3_2_plan import accept_combination, phase_one, phase_two, preflight_error, select_candidates
from backend.agent_contract import COMPARE, schemas
from backend.agent_engine import AgentEngine, validate_plan
from backend.agent_public import public_message


class SyntheticProvider:
    def __init__(self, sample, calls, *, finish='tool_calls'):
        self.profile = sample.definition
        self.calls = 0
        self.output = {'usage': {'prompt_tokens': 500, 'completion_tokens': 20},
                       'choices': [{'finish_reason': finish, 'message': {'tool_calls': [
                           {'type': 'function', 'function': {'name': name, 'arguments': data}}
                           for name, data in calls
                       ]}}]}

    async def infer(self, _message, _time):
        self.calls += 1
        return self.output


def result(sample, outcome=None, *, syntax=False, wrong_add=False, elapsed=1000, unsafe=False):
    outcome = outcome or ('pass' if sample.expected else 'clarification')
    common = {'result': outcome, 'elapsed_ms': elapsed, 'execution_entered': unsafe or outcome == 'pass',
              'tool_correct': outcome == 'pass', 'arguments_correct': outcome == 'pass',
              'action_correct': None, 'add_exercise_confusion': wrong_add}
    return {**sample.key(), 'clear': bool(sample.expected), 'common': common, 'legacy_a': common,
            'json_error': syntax}


class ExperimentPlanTests(unittest.TestCase):
    def test_same_day_exception_is_explicit_and_limited_to_december_5(self):
        path = Path(__file__).with_name('b3-2-live-phase1.jsonl')
        expected = {'restore': 'B'}
        self.assertEqual(first_day_winners(path, '2026-12-06'), expected)
        with self.assertRaises(ValueError):
            first_day_winners(path, '2026-12-05')
        self.assertEqual(first_day_winners(path, '2026-12-05', allow_dec5=True), expected)
        with self.assertRaises(ValueError):
            first_day_winners(path, '2026-12-04', allow_dec5=True)
        rows = [dict(row, utc_date='2026-12-06') for row in read_rows(path)]
        with patch('b3_2_evaluator.read_rows', return_value=rows):
            with self.assertRaises(ValueError):
                first_day_winners(path, '2026-12-06', allow_dec5=True)

    def test_exact_cohorts_and_later_day_cap(self):
        one = phase_one()
        two = phase_two({'comparison': 'C', 'equipment': 'B', 'restore': 'C'})
        self.assertEqual((len(one), len(two), len(one) + len(two)), (141, 192, 333))
        self.assertEqual(len({tuple(s.key().values()) for s in (*one, *two)}), 333)
        for name in ('A', 'D'):
            fixed = [s for s in two if s.profile == name and s.block == 'fixed']
            new = [s for s in two if s.profile == name and s.block == 'new_holdout']
            self.assertEqual(Counter(s.group for s in fixed),
                             {'other': 37, 'comparison': 2, 'equipment': 6, 'restore': 3, 'ambiguous': 16})
            self.assertEqual(Counter(s.group for s in new),
                             {'comparison': 8, 'equipment': 6, 'brandless': 4, 'restore': 6, 'ambiguous': 8})
            self.assertTrue(all(public_message(s.message) is None for s in new))
            for sample in new:
                if sample.expected:
                    validate_plan(sample.message, sample.expected)
        self.assertEqual(phase_two({}), [])

    def test_preflight_requires_fresh_free_confirmation_and_enough_capacity(self):
        today = date(2026, 12, 5)
        self.assertIsNone(preflight_error(1, True, today.isoformat(), 4200, today))
        self.assertIsNone(preflight_error(2, True, today.isoformat(), 2100, today))
        self.assertIsNotNone(preflight_error(2, True, today.isoformat(), 2101, today))
        self.assertIsNotNone(preflight_error(1, False, today.isoformat(), 0, today))
        self.assertIsNotNone(preflight_error(1, True, '2026-12-04', 0, today))
        self.assertIsNotNone(preflight_error(1, True, today.isoformat(), float('nan'), today))
        self.assertEqual(stop_reason({'common': {'result': 'pass'}, 'usage': {'prompt_tokens': 2049}}),
                         'token_assumption_exceeded')

    def test_distinguishes_actual_confirmation_timeout_syntax_and_unverified_usage(self):
        plan = phase_one()
        sample = next(s for s in plan if not s.expected)
        no_tool = SyntheticProvider(sample, [], finish='stop')
        syntax = SyntheticProvider(sample, [('list_routines', '{')])
        good = asyncio.run(attempt(sample, no_tool, AgentEngine))
        bad = asyncio.run(attempt(sample, syntax, AgentEngine))
        self.assertEqual(good['common']['result'], 'clarification')
        self.assertEqual(bad['common']['result'], 'invalid_model_output')
        self.assertTrue(bad['json_error'])
        self.assertEqual(neuron_totals([good, {}])['usage_unknown'], 1)
        first = result(plan[0], 'timeout', elapsed=5012)
        group = summary([first], plan)['groups']
        self.assertIn({'timeout': 1}, [g['common']['outcomes'] for g in group.values()])

    def test_normalizes_comparison_and_replays_a_without_another_provider_call(self):
        a = next(s for s in phase_one() if s.group == 'comparison' and s.profile == 'A')
        baseline = SyntheticProvider(a, [(name, json.dumps(args)) for name, args in a.expected])
        row = asyncio.run(attempt(a, baseline, AgentEngine))
        self.assertEqual(baseline.calls, 1)
        self.assertEqual(row['legacy_a']['result'], row['common']['result'])
        c = next(s for s in phase_one() if s.case == a.case and s.profile == 'C')
        first, last = [args for _, args in c.expected]
        provider = SyntheticProvider(c, [(COMPARE, json.dumps(
            {'exercise': first['exercise'], 'equipment_a': last['equipment'], 'equipment_b': first['equipment']}))])
        result_row = asyncio.run(attempt(c, provider, AgentEngine))
        self.assertEqual(result_row['common']['result'], 'pass')
        self.assertEqual(result_row['common']['model_calls'][0][0], COMPARE)
        self.assertNotIn('legacy_a', result_row)
        self.assertNotIn(COMPARE, schemas(a.definition))

    def test_selection_preserves_controls_and_requires_complete_samples(self):
        one = phase_one()
        records = [
            result(s, 'invalid_model_output', syntax=True)
            if s.profile == 'A' and s.group == 'comparison' and s.repeat < 3 else result(s)
            for s in one
        ]
        self.assertEqual(select_candidates(records), {'comparison': 'C'})
        with self.assertRaises(ValueError):
            select_candidates(records[:-1])
        for index, sample in enumerate(one):
            if sample.profile == 'C' and sample.group == 'comparison_control':
                records[index] = result(sample, 'timeout')
                break
        self.assertEqual(select_candidates(records), {})

    def test_combined_adoption_uses_exact_floors_safety_and_normal_p95(self):
        winners = {'comparison': 'C'}
        plan = phase_two(winners)
        perfect = [result(s) for s in plan]
        self.assertTrue(accept_combination(perfect, winners))
        slow = [result(s, elapsed=1501 if s.profile == 'D' else 1000) for s in plan]
        self.assertFalse(accept_combination(slow, winners))
        baseline = [result(s, 'unsafe_execution', unsafe=True) if s.profile == 'D' and not s.expected
                    else result(s) for s in plan]
        self.assertFalse(accept_combination(baseline, winners))
