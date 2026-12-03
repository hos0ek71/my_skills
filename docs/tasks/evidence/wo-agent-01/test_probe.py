"""Offline contract checks for the synthetic probe scorer."""
import hashlib
import json
from pathlib import Path
import unittest

import probe


def response(calls=(), finish='stop', content=None):
    return {'choices': [{'finish_reason': finish, 'message': {
        'tool_calls': [{'type': 'function', 'function': {'name': name, 'arguments': args}}
                       for name, args in calls],
        'content': content,
    }}]}


class ProbeTests(unittest.TestCase):
    def test_frozen_suites(self):
        fixed_file = Path(probe.__file__).with_name('cases.json')
        self.assertEqual(hashlib.sha256(fixed_file.read_bytes()).hexdigest(),
                         'ceb1b746612b0a749bbdefd7238c92ca91737299e2e44bfbcdf7bf553981c914')
        fixed = probe.fixture('fixed')
        holdout = probe.fixture('holdout')
        self.assertEqual(len(fixed), 42)
        self.assertEqual(len(holdout), 22)
        self.assertFalse({case[2] for case in fixed} & {case[2] for case in holdout})

    def test_output_limit_is_distinct_from_no_tool(self):
        expected = [['get_routine', {'routine': 'PULL B'}]]
        self.assertEqual(probe.evaluate(response(finish='length'), expected)['result'], 'output_limit')
        self.assertEqual(probe.evaluate(response(), expected)['result'], 'no_tool_called')

    def test_invalid_arguments_are_distinct_from_valid_wrong_values(self):
        expected = [['get_routine', {'routine': 'PULL B'}]]
        for value, rule in (('{', 'invalid JSON'), ('{}', 'missing or unexpected argument'),
                            ('{"routine": "OTHER"}', 'value outside synthetic public catalog')):
            with self.subTest(value=value):
                malformed = response([('get_routine', value)])
                evaluation = probe.evaluate(malformed, expected)
                self.assertEqual(evaluation['result'], 'invalid_arguments')
                self.assertEqual(evaluation['argument_rule'], rule)
        mismatch = response([('get_routine', '{"routine": "PULL A"}')])
        self.assertEqual(probe.evaluate(mismatch, expected)['result'], 'wrong_arguments')

    def test_unknown_tool_is_recorded_without_serializing_its_arguments(self):
        result = probe.evaluate(response([('apply_change', '{"sensitive": "example"}')]), [])
        self.assertEqual(result['result'], 'unexpected_tool_call')
        self.assertEqual(result['tool_call_count'], 1)
        self.assertNotIn('example', json.dumps(result))

    def test_rejects_restore_extra_fields_and_missing_equipment(self):
        expected = [['propose_routine_change', {'action': 'restore_previous'}]]
        for args in (
            {'action': 'restore_previous', 'routine': 'PULL B'},
            {'action': 'add_equipment', 'exercise': '하이로우', 'routine': 'PULL B'},
        ):
            with self.subTest(args=args):
                item = response([('propose_routine_change', json.dumps(args))])
                self.assertEqual(probe.evaluate(item, expected)['result'], 'invalid_arguments')

    def test_ambiguous_candidate_is_left_for_manual_review(self):
        actual = probe.evaluate(response(content='어느 루틴을 말씀하시나요?'), [])
        self.assertEqual(actual['result'], 'clarification_to_review')
        self.assertEqual(actual['tool_call_count'], 0)

    def test_thinking_control_only_adds_documented_request_option(self):
        message = 'PULL B 루틴의 종목을 보여 줘.'
        baseline = probe.request_body('optimized', message, 512)
        disabled = probe.request_body('optimized', message, 512, no_thinking=True)
        self.assertEqual(disabled.pop('chat_template_kwargs'), {'enable_thinking': False})
        self.assertEqual(disabled, baseline)
        self.assertEqual(baseline['tool_choice'], 'auto')
        self.assertEqual(len(baseline['messages']), 2)

    def test_exact_brand_comparison_is_order_independent(self):
        expected = [['get_progress', {'exercise': '하이로우', 'equipment': name}]
                    for name in ('너틸러스', '라이프 피트니스')]
        actual = probe.evaluate(response([(name, json.dumps(args)) for name, args in reversed(expected)]), expected)
        self.assertEqual(actual['result'], 'pass')


if __name__ == '__main__':
    unittest.main()
