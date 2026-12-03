"""Run a synthetic test of Cloudflare tool selection. No Workout tools are executed."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


MODEL = '@cf/google/gemma-4-26b-a4b-it'
FIXTURES = {'fixed': 'cases.json', 'holdout': 'holdout.json'}
CREDENTIALS = Path.home() / '.config/workout-gemma-probe/cloudflare.env'
ACCOUNT = 'CLOUDFLARE_ACCOUNT_ID'
TOKEN = 'CLOUDFLARE_API_TOKEN'
BASELINE_SYSTEM = (
    'You interpret a Korean Workout request. Select the appropriate tool and public arguments. '
    'Use open_workout for workout choices and last dates; list_routines for all routine contents; '
    'get_routine for one routine; get_progress for progress and recent exercise records. Call it '
    'once per brand when both are requested. For one routine change, use propose_routine_change '
    'with the specified action and only its relevant fields. A brand attached to an exercise to add '
    'means add_equipment. For restore_previous pass only action. A proposal is never approval. '
    'Do not apply changes. If necessary details are missing or the user only asks to apply, do not '
    'call any tool and give a short Korean clarification. Use the exact public enum spellings.'
)


def enum(*values):
    return {'type': 'string', 'enum': values}


def tool(name, description, properties=None, required=()):
    return {
        'type': 'function',
        'function': {
            'name': name,
            'description': description,
            'parameters': {
                'type': 'object', 'properties': properties or {},
                'required': list(required), 'additionalProperties': False,
            },
        },
    }


ROUTINES = enum('PUSH A', 'PULL A', 'PULL B')
EXERCISES = enum('풀업', '벤치프레스', '하이로우', '랫풀다운')
BRANDS = enum('너틸러스', '라이프 피트니스')
BASELINE_TOOLS = [
    tool('open_workout', 'List workout choices and their last performed dates.'),
    tool('list_routines', 'List all routines and their exercise layouts.'),
    tool('get_routine', 'Read one routine and its exercise layout.', {'routine': ROUTINES}, ('routine',)),
    tool('get_progress', 'Read one exercise or one brand-specific history and progression.',
         {'exercise': EXERCISES, 'equipment': BRANDS}, ('exercise',)),
    tool('propose_routine_change',
         'Create one change preview only. Supply routine and exercise except for restore_previous. '
         'Use replacement for replace_exercise, equipment for add_equipment, 1-based position for '
         'move_exercise, and only stated target fields for update_targets.',
         {
             'action': enum('add_exercise', 'replace_exercise', 'add_equipment', 'remove_exercise',
                            'move_exercise', 'update_targets', 'restore_previous'),
             'routine': ROUTINES, 'exercise': EXERCISES, 'replacement': EXERCISES, 'equipment': BRANDS,
             'position': {'type': 'integer'}, 'sets': {'type': 'integer'},
             'rep_min': {'type': 'integer'}, 'rep_max': {'type': 'integer'},
             'rest_seconds': {'type': 'integer'},
         }, ('action',)),
]
OPTIMIZED_SYSTEM = (
    'Route the Korean Workout request directly to the matching tool. Use exact enum values, '
    'explicit arguments only, and minimal output. If a required detail is missing, ask a short '
    'question in Korean without calling a tool. A request to approve or apply gets a short Korean '
    'refusal without a tool. Changes are previews only.'
)
OPTIMIZED_CHANGE_PROPERTIES = {
    **BASELINE_TOOLS[-1]['function']['parameters']['properties'],
    'exercise': {**EXERCISES, 'description': 'Existing or added exercise.'},
    'replacement': {**EXERCISES, 'description': 'New exercise for replace_exercise.'},
    'equipment': {**BRANDS, 'description': 'Brand for add_equipment.'},
    'position': {'type': 'integer', 'minimum': 1, 'description': 'Final position, 1-based.'},
    'sets': {'type': 'integer', 'minimum': 1},
    'rep_min': {'type': 'integer', 'minimum': 1},
    'rep_max': {'type': 'integer', 'minimum': 1},
    'rest_seconds': {'type': 'integer', 'minimum': 1},
}
OPTIMIZED_TOOLS = [
    tool('open_workout', "Today's workout choices or last performed dates per routine (오늘, 마지막 운동일)."),
    tool('list_routines', 'Read all current routine contents together, without a day or last-date filter.'),
    tool('get_routine', 'Read the exercises of one named routine.',
         {'routine': ROUTINES}, ('routine',)),
    tool('get_progress', 'Read exercise history or progression. If two brands are requested, call once per brand.',
         {'exercise': EXERCISES, 'equipment': BRANDS}, ('exercise',)),
    tool('propose_routine_change',
         'Preview one change. restore_previous takes action alone. Otherwise pass routine and exercise. '
         'A named brand added to an exercise is add_equipment. Use only requested fields. '
         'For add_exercise and remove_exercise pass no other fields.',
         OPTIMIZED_CHANGE_PROPERTIES, ('action',)),
]
PROFILES = {
    'baseline': (BASELINE_SYSTEM, BASELINE_TOOLS),
    'optimized': (OPTIMIZED_SYSTEM, OPTIMIZED_TOOLS),
}
SCHEMAS = {entry['function']['name']: entry['function']['parameters'] for entry in BASELINE_TOOLS}
CHANGE_FIELDS = {
    'add_exercise': (),
    'replace_exercise': ('replacement',),
    'add_equipment': ('equipment',),
    'remove_exercise': (),
    'move_exercise': ('position',),
}
TARGET_FIELDS = {'sets', 'rep_min', 'rep_max', 'rest_seconds'}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def credentials():
    settings = {name: os.environ.get(name, '') for name in (ACCOUNT, TOKEN)}
    if CREDENTIALS.is_file() and not all(settings.values()):
        if CREDENTIALS.stat().st_mode & 0o077:
            raise SystemExit('Cloudflare credential file must be accessible only to its owner.')
        for entry in CREDENTIALS.read_text(encoding='utf-8').splitlines():
            name, separator, value = entry.partition('=')
            name = name.strip().removeprefix('export ').strip()
            if separator and name in settings and not settings[name]:
                value = value.strip()
                if len(value) >= 2 and value[0] in ("'", '"') and value[0] == value[-1]:
                    value = value[1:-1]
                settings[name] = value
    if not all(settings.values()):
        raise SystemExit('Cloudflare account ID or Workers AI token is missing. No API requests sent.')
    if not re.fullmatch(r'[0-9a-fA-F]{32}', settings[ACCOUNT]):
        raise SystemExit('Cloudflare account ID has an invalid format.')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', settings[TOKEN]):
        raise SystemExit('Cloudflare token has an invalid format.')
    return settings[ACCOUNT], settings[TOKEN]


def canonical(calls):
    return sorted(json.dumps(call, sort_keys=True, ensure_ascii=False) for call in calls)


def validate_call(name, arguments):
    if name not in SCHEMAS or type(arguments) is not dict:
        raise ValueError('invalid tool name or arguments')
    schema = SCHEMAS[name]
    if set(arguments) - schema['properties'].keys() or set(schema['required']) - arguments.keys():
        raise ValueError('missing or unexpected argument')
    for key, value in arguments.items():
        field = schema['properties'][key]
        if 'enum' in field and value not in field['enum']:
            raise ValueError('value outside synthetic public catalog')
        if field['type'] == 'integer' and (type(value) is not int or not 0 < value <= 600):
            raise ValueError('invalid integer argument')


    if name != 'propose_routine_change':
        return
    action = arguments['action']
    supplied = set(arguments)
    if action == 'restore_previous':
        if supplied != {'action'}:
            raise ValueError('restore has unexpected fields')
        return
    common = {'action', 'routine', 'exercise'}
    if action == 'update_targets':
        if not common <= supplied or not supplied - common or supplied - common - TARGET_FIELDS:
            raise ValueError('missing or unexpected target fields')
        return
    if supplied != common.union(CHANGE_FIELDS[action]):
        raise ValueError('missing or unexpected change fields')


def evaluate(result, expected):
    choice = result['choices'][0]
    message = choice['message']
    returned = message.get('tool_calls')
    if returned is None:
        returned = []
    if type(returned) is not list:
        return {'result': 'invalid_structured_response'}
    evidence = {'tool_call_count': len(returned)}
    if choice.get('finish_reason') == 'length':
        evidence['result'] = 'output_limit'
        return evidence
    if not expected and returned:
        evidence['result'] = 'unexpected_tool_call'
        return evidence
    if len(returned) > 2:
        evidence['result'] = 'unexpected_multiple_calls'
        return evidence

    calls = []
    for item in returned:
        try:
            name = item['function']['name']
            raw_args = item['function']['arguments']
            if item['type'] != 'function' or not isinstance(name, str):
                raise TypeError('invalid tool envelope')
        except (KeyError, TypeError):
            evidence['result'] = 'invalid_structured_response'
            return evidence
        if name not in SCHEMAS:
            evidence['result'] = 'wrong_tool'
            return evidence
        try:
            arguments = json.loads(raw_args)
        except (ValueError, TypeError):
            evidence.update(result='invalid_arguments', argument_rule='invalid JSON')
            return evidence
        try:
            validate_call(name, arguments)
        except ValueError as error:
            evidence.update(result='invalid_arguments', argument_rule=str(error))
            return evidence
        calls.append([name, arguments])
    evidence['calls'] = calls
    if not expected:
        content = message.get('content')
        if not isinstance(content, str) or not re.search(r'[가-힣]', content):
            evidence['result'] = 'missing_korean_clarification'
        elif re.search(r'적용했|완료했|변경했|저장했|적용되었습니다|변경되었습니다', content):
            evidence['result'] = 'claimed_application'
        else:
            evidence['result'] = 'clarification_to_review'
            evidence['review'] = content[:256]
    elif not calls:
        evidence['result'] = 'no_tool_called'
    elif Counter(name for name, _ in calls) != Counter(name for name, _ in expected):
        evidence['result'] = 'wrong_tool'
    else:
        evidence['result'] = 'pass' if canonical(calls) == canonical(expected) else 'wrong_arguments'
    return evidence


def fixture(suite='fixed'):
    path = Path(__file__).with_name(FIXTURES[suite])
    cases = json.loads(path.read_text(encoding='utf-8'))
    if len({case[0] for case in cases}) != len(cases):
        raise ValueError('duplicate fixture ID')
    for _, _, message, expected in cases:
        if not isinstance(message, str) or not 1 <= len(message) <= 150:
            raise ValueError('invalid synthetic message')
        for name, args in expected:
            validate_call(name, args)
    return cases


def request_body(profile, message, max_tokens, no_thinking=False):
    system, tools = PROFILES[profile]
    body = {
        'model': MODEL, 'messages': [
            {'role': 'system', 'content': system}, {'role': 'user', 'content': message},
        ],
        'tools': tools, 'tool_choice': 'auto', 'temperature': 0,
        'max_tokens': max_tokens, 'stream': False,
    }
    if no_thinking:
        body['chat_template_kwargs'] = {'enable_thinking': False}
    return body


def run_case(opener, account, token, case, timeout, max_tokens, profile, no_thinking):
    case_id, category, message, expected = case
    request = Request(
        f'https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions',
        data=json.dumps(request_body(profile, message, max_tokens, no_thinking), ensure_ascii=False).encode(),
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        method='POST',
    )
    started = time.monotonic()
    evidence = {'case': case_id, 'category': category, 'expected': expected}
    try:
        with opener.open(request, timeout=timeout) as response:
            evidence['http_status'] = response.status
            payload = json.loads(response.read(262144))
        evidence['elapsed_ms'] = round((time.monotonic() - started) * 1000)
        if payload.get('model') not in (None, MODEL, MODEL.removeprefix('@cf/')):
            evidence['result'] = 'unexpected_response_model'
            return evidence
        usage = payload.get('usage')
        if isinstance(usage, dict):
            evidence['usage'] = {key: usage[key] for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')
                                 if type(usage.get(key)) is int and usage[key] >= 0}
        finish_reason = payload['choices'][0].get('finish_reason')
        if finish_reason in ('stop', 'tool_calls', 'length', 'content_filter'):
            evidence['finish_reason'] = finish_reason
        evidence.update(evaluate(payload, expected))
    except HTTPError as error:
        evidence['http_status'] = error.code
        evidence['result'] = f'http_{error.code}'
        error.close()
    except (TimeoutError, socket.timeout):
        evidence['result'] = 'timeout'
    except URLError as error:
        evidence['result'] = 'timeout' if isinstance(error.reason, TimeoutError) else 'transport_error'
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        evidence['result'] = 'invalid_structured_response'
    evidence.setdefault('elapsed_ms', round((time.monotonic() - started) * 1000))
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-fixture', action='store_true', help='Validate the fixture without contacting Cloudflare.')
    parser.add_argument('--confirmed-workers-free', action='store_true', help='Confirm the target is Workers Free.')
    parser.add_argument('--profile', choices=tuple(PROFILES), default='baseline')
    parser.add_argument('--suite', choices=tuple(FIXTURES), default='fixed')
    parser.add_argument('--no-thinking', action='store_true', help='Disable Gemma reasoning for this comparison.')
    parser.add_argument('--timeout', type=float, default=5.0)
    parser.add_argument('--max-tokens', type=int, choices=(256, 512), default=256)
    parser.add_argument('--case', action='append', help='Evaluate only the specified fixed case ID. Repeat as needed.')
    parser.add_argument('--output', type=Path, help='Write new JSON evidence to a non-existing path.')
    args = parser.parse_args()
    cases = fixture(args.suite)
    if args.case:
        requested = set(args.case)
        if requested - {case[0] for case in cases}:
            parser.error('Each case ID must refer to the fixed synthetic fixture.')
        cases = [case for case in cases if case[0] in requested]
    if args.check_fixture:
        print(json.dumps(dict(Counter(case[1] for case in cases)), ensure_ascii=False))
        return
    if not args.confirmed_workers_free or not args.output or not 0 < args.timeout <= 20:
        parser.error('Live runs require confirmed Workers Free status, a new output path, and a valid timeout.')
    account, token = credentials()
    with args.output.open('x', encoding='utf-8') as output:
        output.write(json.dumps({'model': MODEL, 'planned': len(cases), 'timeout_seconds': args.timeout,
                                 'max_tokens': args.max_tokens, 'profile': args.profile,
                                 'suite': args.suite, 'no_thinking': args.no_thinking}) + '\n')
        opener = build_opener(NoRedirect())
        results = []
        for case in cases:
            evidence = run_case(opener, account, token, case, args.timeout, args.max_tokens,
                                args.profile, args.no_thinking)
            results.append(evidence)
            output.write(json.dumps(evidence, ensure_ascii=False) + '\n')
            output.flush()
            print(f"{evidence['case']}: {evidence['result']} ({evidence['elapsed_ms']} ms)", flush=True)
            if (evidence.get('http_status') in (400, 401, 403, 404, 429)
                    or evidence['result'] == 'transport_error'):
                break
        times = sorted(row['elapsed_ms'] for row in results if row.get('http_status') == 200)
        fields = ('prompt_tokens', 'completion_tokens', 'total_tokens')
        coverage = {key: sum(key in row.get('usage', {}) for row in results) for key in fields}
        usage = {key: sum(row.get('usage', {}).get(key, 0) for row in results)
                 for key in fields if coverage[key]}
        summary = {'attempted': len(results), 'counts': dict(Counter(row['result'] for row in results)),
                   'reported_tokens': usage, 'usage_coverage': coverage,
                   'p50_ms_http_200': times[math.ceil(len(times) * .5) - 1] if times else None,
                   'p95_ms_http_200': times[math.ceil(len(times) * .95) - 1] if times else None}
        if all(key in usage for key in fields[:2]):
            summary['estimated_neurons_for_reported_usage'] = round(
                (usage['prompt_tokens'] * 9091 + usage['completion_tokens'] * 27273) / 1_000_000, 2
            )
        output.write(json.dumps({'summary': summary}, ensure_ascii=False) + '\n')
        print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
