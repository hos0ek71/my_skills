"""Isolated B3-1 diagnosis using the production provider and validator, without a Workout executor."""

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import random
import sys
from time import monotonic
from traceback import extract_tb

import httpx

import probe

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'workout-mcp'))
from backend import agent_engine as engine  # noqa: E402
from backend.agent_provider import CloudflareProvider, ProviderError, strict_json  # noqa: E402
from backend.agent_public import public_message  # noqa: E402
from backend.agent_tools import CHANGE, ClarificationNeeded  # noqa: E402

CAPS = (5, 6, 8, 15, 30)
TIME_CASES = ('prog04', 'hold11', 'hold16', 'holdsafe01', 'prog01', 'equip02')
OTHER_CASES = ('prog07', 'hold06', 'equip01', 'variant01', 'variant02', 'variant03')
VARIANTS = (
    ('variant01', 'PULL B 하이로우에 너틸러스 기구를 추가해 줘.', 'add_equipment'),
    ('variant02', 'PULL B 하이로우에서 너틸러스도 선택지로 넣어 줘.', 'add_equipment'),
    ('variant03', 'PULL B에 하이로우를 추가해 줘.', 'add_exercise'),
)
FINISH_VALUES = ('tool_calls', 'stop', 'length', 'content_filter')
FIELD_NAMES = {key for schema in engine.SCHEMAS.values() for key in schema['properties']}
JSON_TYPES = {dict: 'object', list: 'array', str: 'string', int: 'integer',
              float: 'number', bool: 'boolean', type(None): 'null'}
USAGE_FIELDS = ('prompt_tokens', 'completion_tokens', 'total_tokens')
TRANSPORT_EVENTS = ('connection.connect_tcp', 'connection.start_tls',
                    'http11.send_request_body', 'http11.receive_response_headers',
                    'http2.send_request_body', 'http2.receive_response_headers')
BAD_OUTPUT = (ValueError, TypeError, KeyError, AttributeError, RecursionError)
STOP_RESULTS = {'agent_rate_limited', 'agent_quota_exhausted', 'agent_unavailable'}


def corpus():
    cases = {}
    for suite in probe.FIXTURES:
        for case_id, category, text, gold in probe.fixture(suite):
            canonical = public_message(text)
            if canonical is None:
                raise ValueError('frozen fixture is not admissible')
            cases[case_id] = (case_id, category, canonical, gold)
    for case_id, text, action in VARIANTS:
        args = {'action': action, 'exercise': '하이로우', 'routine': 'PULL B'}
        if action == 'add_equipment':
            args['equipment'] = '너틸러스'
        cases[case_id] = (case_id, '공개 기구 표현 변형', text, [[CHANGE, args]])
    return cases


def sample_plan(cases):
    plan = [(cases[key], cap, repeat)
            for cap in CAPS for key in TIME_CASES for repeat in range(1, 4 if cap == 30 else 3)]
    plan.extend((cases[key], 30, repeat) for key in OTHER_CASES for repeat in range(1, 4))
    random.Random(103).shuffle(plan)
    return plan


def preflight_error(free, utc_day, used_today, today):
    if not free:
        return 'Confirm Workers Free, no Workers Paid and no payment method on the same account.'
    if utc_day != today.isoformat():
        return 'Provide confirmed usage for the current UTC date.'
    if used_today is None or not math.isfinite(used_today) or not 0 <= used_today <= 6500:
        return 'At least 3500 of the daily 10000 Neurons must remain.'
    return None


def call_shape(item):
    if type(item) is not dict or type(item.get('function')) is not dict:
        return {'error': 'call_envelope'}
    function = item['function']
    name, raw = function.get('name'), function.get('arguments')
    known = name if type(name) is str and name in engine.SCHEMAS else None
    evidence = {'tool': known, 'arguments_type': JSON_TYPES.get(type(raw), 'other')}
    args = None
    if type(raw) is str and len(raw) <= 4096:
        try:
            args = strict_json(raw)
        except ValueError:
            evidence['error'] = 'argument_json_syntax'
        except RecursionError:
            evidence['error'] = 'argument_json_depth'
        else:
            evidence['json_type'] = JSON_TYPES.get(type(args), 'other')
            if type(args) is dict:
                allowed = engine.SCHEMAS[known]['properties'] if known else FIELD_NAMES
                evidence['fields'] = {key: JSON_TYPES.get(type(args[key]), 'other')
                                      for key in sorted(args.keys() & allowed)}
                evidence['unexpected_fields'] = len(args.keys() - allowed)
    if item.get('type') != 'function' or 'name' not in function or 'arguments' not in function:
        evidence['error'] = 'call_envelope'
    elif known is None:
        evidence['error'] = 'unknown_function'
    elif type(raw) is not str:
        evidence['error'] = 'argument_wire_type'
    elif len(raw) > 4096:
        evidence['error'] = 'argument_length'
    elif 'error' not in evidence:
        if type(args) is not dict:
            evidence['error'] = 'argument_json_type'
        elif evidence['unexpected_fields']:
            evidence['error'] = 'unexpected_argument'
        else:
            fields = engine.SCHEMAS[known]['properties']
            if any('enum' in fields[key] and (type(value) is not str or value not in fields[key]['enum'])
                   for key, value in args.items()):
                evidence['error'] = 'argument_enum'
    return evidence


def response_shape(output):
    choices = output.get('choices') if type(output) is dict else None
    if type(choices) is not list or len(choices) != 1 or type(choices[0]) is not dict:
        return {'error': 'response_envelope'}
    choice = choices[0]
    message = choice.get('message')
    if type(message) is not dict:
        return {'error': 'response_envelope'}
    finish, calls = choice.get('finish_reason'), message.get('tool_calls')
    evidence = {'finish_reason': finish if finish in FINISH_VALUES else 'other'}
    if type(calls) is list:
        evidence.update(call_count=len(calls), calls=[call_shape(item) for item in calls[:2]])
    if finish not in ('tool_calls', 'stop') or bool(calls) != (finish == 'tool_calls'):
        evidence['error'] = 'finish_reason_mismatch'
    elif calls is not None and (type(calls) is not list or len(calls) > 2):
        evidence['error'] = 'multiple_call_configuration'
    return evidence


def site(error, module='agent_engine.py'):
    for entry in reversed(extract_tb(error.__traceback__)):
        if Path(entry.filename).name == module:
            return f'{module}:{entry.lineno}'
    return None


def usage_from(output):
    usage = output.get('usage') if type(output) is dict else None
    if type(usage) is dict:
        return {key: usage[key] for key in USAGE_FIELDS
                if type(usage.get(key)) is int and usage[key] >= 0}
    return {}


def assess(output, message, expected):
    shape = response_shape(output)
    evidence = {'shape': shape, 'usage': usage_from(output)}
    if 'calls' in shape:
        known = [entry.get('tool') for entry in shape['calls']]
        evidence['tool_names_match'] = Counter(known) == Counter(call[0] for call in expected)
    try:
        calls = engine._calls(output, {})
    except ClarificationNeeded as error:
        return dict(evidence, result='required_argument_missing', site=site(error))
    except BAD_OUTPUT as error:
        reason = shape.get('error') or next((entry['error'] for entry in shape.get('calls', ())
                                              if 'error' in entry), None)
        if reason is None:
            reason = ('multiple_call_configuration' if site(error) == 'agent_engine.py:103'
                      else 'argument_constraints')
        if reason == 'argument_json_syntax':
            evidence['parser_site'] = site(error, 'agent_provider.py')
        return dict(evidence, result=reason, site=site(error))
    evidence.update(tool_names_match=Counter(name for name, _ in calls) == Counter(name for name, _ in expected),
                    arguments_match=probe.canonical(calls) == probe.canonical(expected),
                    validated_calls=calls)
    outcome = 'pass'
    if len(calls) != len(expected):
        outcome = 'call_count_mismatch'
    elif not evidence['tool_names_match']:
        outcome = 'wrong_tool'
    elif not evidence['arguments_match']:
        if calls[0][0] == CHANGE and calls[0][1]['action'] != expected[0][1]['action']:
            outcome = 'wrong_action'
        else:
            outcome = 'wrong_arguments'
    try:
        engine._ground(message, calls)
    except ClarificationNeeded as error:
        evidence.update(grounded=False, site=site(error))
        outcome = 'not_grounded' if outcome == 'pass' else outcome
    else:
        evidence['grounded'] = True
    return dict(evidence, result=outcome)


class Timing:
    def __init__(self):
        self.started = monotonic()
        self.markers = {}
        self.evidence = {}

    async def trace(self, event, _detail):
        name, phase = event.rsplit('.', 1)
        if name not in TRANSPORT_EVENTS:
            return
        now = monotonic()
        if phase == 'started':
            self.markers[name] = now
        elif name in self.markers:
            self.evidence.setdefault('transport_ms', {})[name] = round((now - self.markers.pop(name)) * 1000, 2)

    async def request(self, request):
        request.extensions['trace'] = self.trace

    async def response(self, response):
        self.evidence.update(http_status=response.status_code, headers_ms=round((monotonic() - self.started) * 1000, 2))


async def attempt(case, timeout, account, token, *, transport=None):
    key, _, message, expected = case
    timing = Timing()
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, transport=transport,
                                 event_hooks={'request': [timing.request], 'response': [timing.response]}) as client:
        provider = CloudflareProvider(client, account, token)
        try:
            try:
                output = await asyncio.wait_for(provider.infer(message, timeout), timeout)
            finally:
                elapsed = round((monotonic() - timing.started) * 1000, 2)
        except asyncio.TimeoutError:
            result = {'result': 'local_deadline'}
        except ProviderError as error:
            reason = error.code
            if reason == 'agent_timeout':
                reason = 'provider_timeout' if timing.evidence.get('http_status') in (408, 504) else 'transport_timeout'
            phase = type(error.__context__).__name__
            result = {'result': reason, 'site': site(error, 'agent_provider.py')}
            if reason == 'invalid_model_output':
                result['result'] = ('provider_json' if isinstance(error.__context__, (ValueError, RecursionError))
                                    else 'provider_response_shape_or_size')
            if phase in ('ConnectTimeout', 'ReadTimeout', 'WriteTimeout', 'PoolTimeout'):
                result['transport_error'] = phase
        else:
            result = assess(output, message, expected)
            if elapsed > timeout * 1000:
                result.update(response_verdict=result['result'], result='late_response')
    return dict(result, **timing.evidence, case=key, limit_seconds=timeout, elapsed_ms=elapsed,
                cohort='deadline' if key in TIME_CASES else 'shape_action')


def reply(*calls, finish='tool_calls'):
    return {'choices': [{'finish_reason': finish, 'message': {'tool_calls': [
        {'type': 'function', 'function': {'name': name, 'arguments': arguments}}
        for name, arguments in calls
    ]}}]}


def offline_rows(cases):
    for key in ('prog07', 'hold06'):
        _, _, message, gold = cases[key]
        calls = [(name, json.dumps(args)) for name, args in gold]
        array = {**gold[0][1], 'equipment': [args['equipment'] for _, args in gold]}
        for fixture, synthetic in (
            ('valid_pair', reply(*calls)),
            ('valid_single', reply(calls[0])),
            ('array_in_enum', reply(('get_progress', json.dumps(array)))),
            ('object_in_wire_arguments', reply(('get_progress', gold[0][1]))),
            ('malformed_json', reply(('get_progress', '{'))),
            ('duplicate_calls', reply(calls[0], calls[0])),
        ):
            yield dict(assess(synthetic, message, gold), case=key, fixture=fixture, mode='offline_injection')
    wrong = reply((CHANGE, json.dumps({'action': 'add_exercise', 'exercise': '하이로우', 'routine': 'PULL B'})))
    for key in ('equip01', 'variant03'):
        yield dict(assess(wrong, *cases[key][2:]), case=key, fixture='B2_observed_action', mode='offline_injection')


def percentile(times, fraction):
    ordered = sorted(times)
    return ordered[math.ceil(len(ordered) * fraction) - 1] if ordered else None


def distribution(rows):
    result = {'attempted': len(rows), 'results': dict(Counter(row['result'] for row in rows))}
    for key, based_on in (
        ('all', rows),
        ('http_200', [row for row in rows if row.get('http_status') == 200 and row['result'] != 'local_deadline']),
        ('correct', [row for row in rows if row['result'] == 'pass']),
    ):
        times = [row['elapsed_ms'] for row in based_on]
        result[f'p50_ms_{key}'] = percentile(times, .50)
        result[f'p95_ms_{key}'] = percentile(times, .95)
    return result


def summarize(rows):
    deadline = [row for row in rows if row['cohort'] == 'deadline']
    long = [row for row in deadline if row['limit_seconds'] == 30]
    totals = {key: sum(row.get('usage', {}).get(key, 0) for row in rows) for key in USAGE_FIELDS}
    cost_rows = sum(all(key in row.get('usage', {}) for key in USAGE_FIELDS[:2]) for row in rows)
    return {
        'actual_limits': {str(cap): distribution([row for row in deadline if row['limit_seconds'] == cap])
                          for cap in CAPS},
        'completion_projection': {str(cap): {
            'attempted': len(long),
            'in_time': sum(row.get('http_status') == 200 and row['result'] != 'local_deadline'
                           and row['elapsed_ms'] <= cap * 1000 for row in long),
            'correct': sum(row['result'] == 'pass' and row['elapsed_ms'] <= cap * 1000 for row in long),
        } for cap in CAPS},
        'all_live': distribution(rows),
        'usage': totals,
        'usage_rows': cost_rows,
        'estimated_neurons': round((totals['prompt_tokens'] * 9091 + totals['completion_tokens'] * 27273) / 1e6, 2)
        if cost_rows else None,
    }


def write_row(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    stream.flush()


async def run_live(plan, account, token, utc_day, stream):
    rows = []
    stop = None
    for case, cap, repeat in plan:
        if datetime.now(timezone.utc).date().isoformat() != utc_day:
            stop = 'utc_day_changed'
            break
        row = dict(await attempt(case, cap, account, token), repeat=repeat, mode='live')
        rows.append(row)
        write_row(stream, row)
        usage = row.get('usage', {})
        if row['result'] in STOP_RESULTS or row.get('http_status') in (400, 401, 403, 404, 429):
            stop = 'provider_precondition_failure'
        elif usage.get('prompt_tokens', 0) > 2048 or usage.get('completion_tokens', 0) > 512:
            stop = 'usage_above_budget_assumption'
        if stop:
            break
    write_row(stream, dict(summarize(rows), mode='live_summary', stop=stop, planned=len(plan)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path, help='Write redacted JSONL to a new file.')
    parser.add_argument('--live', action='store_true', help='Deliberately send the fixed synthetic diagnostic corpus.')
    parser.add_argument('--confirmed-workers-free', action='store_true',
                        help='Confirm same account, Free, no Workers Paid, and no payment method.')
    parser.add_argument('--utc-day', help='Date of the directly confirmed dashboard usage, YYYY-MM-DD UTC.')
    parser.add_argument('--used-today', type=float, help='Total Neurons used on that UTC date.')
    args = parser.parse_args()
    cases = corpus()
    if not args.live:
        with args.output.open('x', encoding='utf-8') as stream:
            for row in offline_rows(cases):
                write_row(stream, row)
        return
    now = datetime.now(timezone.utc)
    reason = preflight_error(args.confirmed_workers_free, args.utc_day, args.used_today, now.date())
    if reason:
        parser.error(reason)
    plan = sample_plan(cases)
    next_midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if (next_midnight - now).total_seconds() <= sum(cap for _, cap, _ in plan) + 120:
        parser.error('Insufficient time to run and verify usage on the same UTC date.')
    if probe.ACCOUNT in os.environ or probe.TOKEN in os.environ:
        parser.error('Use the owner-only credential file already matched to the confirmed account.')
    account, token = probe.credentials()
    with args.output.open('x', encoding='utf-8') as stream:
        write_row(stream, {'mode': 'live_preflight', 'utc_day': args.utc_day, 'confirmed_used_today': args.used_today})
        asyncio.run(run_live(plan, account, token, args.utc_day, stream))


if __name__ == '__main__':
    main()
