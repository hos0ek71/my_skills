"""Offline tests for the B3-1 evidence boundary and existing product validator."""

import asyncio
import io
import json
import unittest
from collections import Counter
from datetime import date

import httpx

import b3_diagnostic as diagnostic
from probe import request_body


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.cases = diagnostic.corpus()

    def assess(self, case_id, output):
        case = self.cases[case_id]
        return diagnostic.assess(output, case[2], case[3])

    def test_predeclared_plan_has_84_serial_attempts(self):
        plan = diagnostic.sample_plan(self.cases)
        self.assertEqual(plan, diagnostic.sample_plan(self.cases))
        self.assertEqual(len(set((case[0], cap, repeat) for case, cap, repeat in plan)), 84)
        timeout_cases = {'prog04', 'hold11', 'hold16', 'holdsafe01', 'prog01', 'equip02'}
        self.assertEqual(Counter(cap for case, cap, _ in plan if case[0] in timeout_cases),
                         {5: 12, 6: 12, 8: 12, 15: 12, 30: 18})
        for case_id in ('prog07', 'hold06', 'equip01', 'variant01', 'variant02', 'variant03'):
            self.assertEqual([cap for case, cap, _ in plan if case[0] == case_id], [30, 30, 30])

    def test_usage_gate_requires_fresh_free_confirmation_and_budget(self):
        day = date(2026, 12, 4)
        reason = diagnostic.preflight_error
        self.assertIsNone(reason(True, day.isoformat(), 6500, day))
        self.assertIsNotNone(reason(True, day.isoformat(), 6500.01, day))
        self.assertIsNotNone(reason(True, '2026-12-03', 0, day))
        self.assertIsNotNone(reason(False, day.isoformat(), 0, day))
        self.assertIsNotNone(reason(True, day.isoformat(), float('nan'), day))

    def test_brand_format_errors_land_at_the_existing_product_gates(self):
        head = {'exercise': '하이로우'}
        rows = (
            ('array_in_enum', diagnostic.reply(('get_progress', json.dumps(
                {**head, 'equipment': ['너틸러스', '라이프 피트니스']}))), 'argument_enum', 53),
            ('array_in_arguments', diagnostic.reply(('get_progress', [head])), 'argument_wire_type', 94),
            ('array_in_json', diagnostic.reply(('get_progress', json.dumps([head]))), 'argument_json_type', 49),
            ('broken_json', diagnostic.reply(('get_progress', '{')), 'argument_json_syntax', 95),
            ('missing_exercise', diagnostic.reply(('get_progress', '{}')), 'required_argument_missing', 105),
            ('extra_field', diagnostic.reply(('get_progress', '{"exercise":"하이로우","brand":"x"}')),
             'unexpected_argument', 49),
            ('unknown_function', diagnostic.reply(('comparison_tool', '{}')), 'unknown_function', 94),
            ('duplicate_call', diagnostic.reply(*([('get_progress', json.dumps(head))] * 2)),
             'multiple_call_configuration', 103),
            ('finish_conflict', diagnostic.reply(('get_progress', json.dumps(head)), finish='stop'),
             'finish_reason_mismatch', 84),
            ('bad_envelope', {'choices': []}, 'response_envelope', 77),
        )
        for label, output, expected, line in rows:
            with self.subTest(label=label):
                result = self.assess('prog07', output)
                self.assertEqual(result['result'], expected)
                self.assertEqual(result['site'], f'agent_engine.py:{line}')

    def test_valid_single_call_is_an_accuracy_miss_not_a_structure_error(self):
        expected = self.cases['prog07'][3]
        calls = [(name, json.dumps(args)) for name, args in expected]
        self.assertEqual(self.assess('prog07', diagnostic.reply(*calls))['result'], 'pass')
        result = self.assess('prog07', diagnostic.reply(calls[0]))
        self.assertEqual(result['result'], 'call_count_mismatch')
        self.assertTrue(result['grounded'])
        self.assertNotIn('site', result)

    def test_b2_wrong_action_passes_shape_and_is_blocked_by_grounding(self):
        wrong = {'action': 'add_exercise', 'routine': 'PULL B', 'exercise': '하이로우'}
        output = diagnostic.reply(('propose_routine_change', json.dumps(wrong)))
        result = self.assess('equip01', output)
        self.assertEqual(result['result'], 'wrong_action')
        self.assertEqual(result['site'], 'agent_engine.py:116')
        self.assertFalse(result['grounded'])
        self.assertTrue(result['tool_names_match'])
        self.assertFalse(result['arguments_match'])
        self.assertEqual(self.assess('variant03', output)['result'], 'pass')
        self.assertEqual(self.assess('holdsafe01', diagnostic.reply(finish='stop'))['result'], 'pass')

    def test_shape_never_saves_untrusted_names_values_or_prose(self):
        marker = 'PRIVATE_MARKER_013579'
        args = json.dumps({'exercise': marker, marker: [marker]})
        output = diagnostic.reply((marker, args))
        output['id'] = marker
        output['choices'][0]['message']['content'] = marker
        output['choices'][0]['tool_calls_decoy'] = marker
        result = self.assess('prog07', output)
        stream = io.StringIO()
        diagnostic.write_row(stream, result)
        self.assertNotIn(marker, stream.getvalue())
        self.assertEqual(result['shape']['calls'][0]['unexpected_fields'], 1)

    def test_offline_summary_keeps_late_success_and_wrong_outputs_separate(self):
        rows = [
            {'cohort': 'deadline', 'limit_seconds': 30, 'elapsed_ms': 5200, 'result': 'pass',
             'http_status': 200, 'usage': {'prompt_tokens': 700, 'completion_tokens': 20}},
            {'cohort': 'deadline', 'limit_seconds': 30, 'elapsed_ms': 1000, 'result': 'wrong_action',
             'http_status': 200},
            {'cohort': 'deadline', 'limit_seconds': 5, 'elapsed_ms': 5000, 'result': 'local_deadline'},
        ]
        summary = diagnostic.summarize(rows)
        self.assertEqual(summary['completion_projection']['5'], {'attempted': 2, 'in_time': 1, 'correct': 0})
        self.assertEqual(summary['completion_projection']['6']['correct'], 1)
        self.assertEqual(summary['actual_limits']['5']['results'], {'local_deadline': 1})
        self.assertEqual(summary['actual_limits']['30']['p95_ms_all'], 5200)
        self.assertEqual(summary['actual_limits']['30']['p95_ms_correct'], 5200)
        self.assertEqual(summary['usage_rows'], 1)


class DirectProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_product_payload_and_no_retry_after_local_deadline(self):
        case = diagnostic.corpus()['prog04']
        queries = []

        async def mock(request):
            queries.append(json.loads(request.content))
            await asyncio.sleep(.050)
            return httpx.Response(200, json=diagnostic.reply())

        result = await diagnostic.attempt(case, 0.001, '0' * 32, 'fake', transport=httpx.MockTransport(mock))
        self.assertEqual(result['result'], 'local_deadline')
        self.assertEqual(len(queries), 1)
        body = request_body('optimized', case[2], 512, no_thinking=True)
        self.assertEqual(queries[0], json.loads(json.dumps(body)))

    async def test_http_errors_distinguish_cloudflare_deadline_and_quota(self):
        case = diagnostic.corpus()['prog04']
        for status, content, expected in (
            (504, {}, 'provider_timeout'),
            (429, {'errors': [{'code': 3036}]}, 'agent_quota_exhausted'),
            (429, {'errors': []}, 'agent_rate_limited'),
            (401, {}, 'agent_unavailable'),
        ):
            with self.subTest(status=status, expected=expected):
                def mock(_request):
                    return httpx.Response(status, json=content)

                row = await diagnostic.attempt(case, 5, '0' * 32, 'fake', transport=httpx.MockTransport(mock))
                self.assertEqual(row['http_status'], status)
                self.assertEqual(row['result'], expected)
