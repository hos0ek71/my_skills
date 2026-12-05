"""Run the frozen B3-2 experiment through the local Agent API with a recording executor."""

import argparse
import asyncio
from datetime import date, datetime, timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from time import monotonic

import httpx
from mcp.server.auth.provider import AccessToken

from b3_2_plan import (
    BATCH_SIZE, PHASE_ONE, accept_combination, aggregate, phase_one, phase_two, preflight_error,
    score, select_candidates, validate_sequence,
)
from backend.agent_contract import BASELINE, schemas, tool_definitions
from backend.agent_engine import AgentEngine
from backend.agent_provider import CloudflareProvider, MODEL, OPTIMIZED_SYSTEM, strict_json
from backend.agent_routes import create_isolated_agent_app
from backend.agent_tools import CHANGE
import probe


BASELINE_DIGEST = '64f9b9f1a88bc85006349dce6591d64ea70f09db1dd1609606cec1a601d216f8'
ORIGIN = 'https://synthetic.invalid'
STOP = {'agent_rate_limited', 'agent_quota_exhausted', 'agent_unavailable'}
NEURON_RATES = {'prompt_tokens': 9091, 'completion_tokens': 27273}
PLAN_LIMITS = {'prompt_tokens': 2048, 'completion_tokens': 512}
TYPES = {str: 'string', dict: 'object', list: 'array', int: 'integer', bool: 'boolean', float: 'number'}


def utc_now():
    return datetime.now(timezone.utc)


def legacy_engine(path):
    if sha256(path.read_bytes()).hexdigest() != BASELINE_DIGEST:
        raise ValueError('legacy engine must match the baseline source SHA-256')
    loader = spec_from_file_location('backend.b3_2_legacy_engine', path)
    module = module_from_spec(loader)
    loader.loader.exec_module(module)
    return module.AgentEngine


class RecordingExecutor:
    @staticmethod
    def version():
        return 1

    @staticmethod
    def execute(calls, _version, _deadline):
        return {'state': 'awaiting_approval' if calls[0][0] == CHANGE else 'read_result', 'result': {}}


class RecordedProvider:
    def __init__(self, provider=None, *, output=None, profile=BASELINE):
        self.client = provider
        self.output = output
        self.profile = profile
        self.calls = 0
        self.ready_at = None

    async def infer(self, message, timeout):
        self.calls += 1
        if self.client is not None:
            self.output = await self.client.infer(message, timeout)
        self.ready_at = monotonic()
        return self.output


class SyntheticVerifier:
    @staticmethod
    def verify(token):
        if token == 'synthetic-session':
            return AccessToken(token=token, subject='synthetic-account', client_id='synthetic-client', scopes=[])
        return None


async def local_request(engine_class, provider, message):
    audit = []
    engine = engine_class(provider, RecordingExecutor(), (message,))
    app = create_isolated_agent_app(engine, None, SyntheticVerifier(), ORIGIN, observer=audit.append)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN, trust_env=False) as client:
        started = monotonic()
        response = await client.post('/api/agent/chat', json={'message': message},
                                     headers={'authorization': 'Bearer synthetic-session', 'origin': ORIGIN})
        elapsed = monotonic() - started
    before_validation = provider.ready_at - started if provider.ready_at is not None else elapsed
    return response.json(), audit[-1], elapsed, before_validation


def call_shapes(output, profile):
    offered = schemas(profile)
    try:
        [choice] = output['choices']
        calls = choice['message'].get('tool_calls')
    except (TypeError, ValueError, KeyError, AttributeError):
        return [], False
    shapes = []
    syntax_error = False
    if type(calls) is list:
        for call in calls[:2]:
            if type(call) is not dict or type(call.get('function')) is not dict:
                shapes.append({'error': 'call_envelope'})
                continue
            name = call['function'].get('name')
            known = name if type(name) is str and name in offered else None
            arguments = call['function'].get('arguments')
            shape = {'tool': known, 'arguments_type': TYPES.get(type(arguments), 'other')}
            if type(arguments) is str and len(arguments) <= 4096:
                try:
                    fields = strict_json(arguments)
                    shape['json_type'] = TYPES.get(type(fields), 'other')
                    if type(fields) is dict and known:
                        allowed = offered[known]['properties']
                        shape['fields'] = {key: TYPES.get(type(fields[key]), 'other')
                                           for key in fields.keys() & allowed}
                        shape['unexpected_fields'] = len(fields.keys() - allowed)
                except ValueError:
                    shape['error'] = 'argument_json_rejected'
                    syntax_error = True
                except RecursionError:
                    shape['error'] = 'argument_depth'
            shapes.append(shape)
    return shapes, syntax_error


async def attempt(sample, provider, old_engine):
    recorded = RecordedProvider(provider, profile=sample.definition)
    output, trace, elapsed, prefix = await local_request(AgentEngine, recorded, sample.message)
    elapsed_ms = ms(elapsed)
    common = score(sample, output, trace, elapsed_ms)
    shape, json_error = call_shapes(recorded.output, sample.definition) if recorded.output is not None else ([], False)
    if common['result'] == 'invalid_model_output' and not json_error:
        common['model_failure'] = 'structure_or_schema'
    row = {**sample.key(), 'clear': bool(sample.expected), 'expected': sample.expected,
           'common': common, 'model_shapes': shape, 'json_error': json_error,
           'provider_attempts': recorded.calls, 'proposal_records': 0, 'tokens_issued': 0}
    if 'provider_ms' in trace:
        row['provider_ms'] = trace['provider_ms']
    if 'usage' in trace and NEURON_RATES.keys() <= trace['usage'].keys():
        row['usage'] = trace['usage']
    else:
        row['usage_unknown_reason'] = common['result'] if recorded.output is None else 'usage_not_reported'
    if sample.profile == 'A':
        if recorded.output is None:
            row['legacy_a'] = dict(common)
        else:
            replay = RecordedProvider(output=recorded.output)
            old, old_trace, replay_time, replay_prefix = await local_request(old_engine, replay, sample.message)
            old_trace['model_calls'] = old_trace.get('validated_calls', [])
            row['legacy_a'] = score(sample, old, old_trace, ms(prefix + replay_time - replay_prefix))
    return row


def ms(seconds):
    # Keep an 8.000x second result on the timeout side of the cutoff.
    return round(seconds * 1000, 3)


def neuron_totals(rows):
    measured = [r['usage'] for r in rows if 'usage' in r]
    counts = {key: sum(usage[key] for usage in measured) for key in NEURON_RATES}
    return {'usage_reported': len(measured), 'usage_unknown': len(rows) - len(measured), **counts,
            'known_neurons_estimate': round(sum(counts[key] * rate for key, rate in NEURON_RATES.items()) / 1e6, 2)}


def stop_reason(row):
    result = row['common']['result']
    if result in STOP:
        return result
    if any(row.get('usage', {}).get(key, 0) > limit for key, limit in PLAN_LIMITS.items()):
        return 'token_assumption_exceeded'
    return None


def manifest(phase, plan):
    return {'phase': phase, 'guard': PLAN_LIMITS, 'neurons_per_million': NEURON_RATES,
            'sequence': [{**sample.key(), 'message': sample.message, 'expected': sample.expected}
                         for sample in plan],
            'model': MODEL, 'system': OPTIMIZED_SYSTEM,
            'profiles': [tool_definitions_for(profile) for profile in dict.fromkeys(s.definition for s in plan)]}


def tool_definitions_for(profile):
    return {'comparison': profile.comparison, 'equipment': profile.equipment, 'restore': profile.restore,
            'tools': tool_definitions(profile)}


def can_start(phase, plan, day, confirmed_free, used):
    if len(plan) != BATCH_SIZE[phase]:
        raise ValueError('no qualifying candidates or batch size differs from the approved design')
    error = preflight_error(phase, confirmed_free, day, used, utc_now().date())
    if error:
        raise ValueError(error)


async def check_account(client, account, token):
    base = 'https://api.cloudflare.com/client/v4'
    headers = {'Authorization': f'Bearer {token}'}
    try:
        model = await client.get(f'{base}/accounts/{account}/ai/models/search', headers=headers,
                                 params={'search': MODEL}, timeout=8)
        found = model.status_code == 200 and any(
            row.get('name') == MODEL for row in model.json().get('result', [])
        )
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        found = False
    if not found:
        raise ValueError('approved model could not be verified in the configured account')


async def run(phase, plan, args, old_engine, stream):
    can_start(phase, plan, args.utc_date, args.confirmed_free, args.used_today)
    # Use the same protected file used for account matching. Never prefer shell overrides.
    if probe.ACCOUNT in os.environ or probe.TOKEN in os.environ:
        raise ValueError('clear Cloudflare environment overrides and use the already matched local credential file')
    account, token = probe.credentials()
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        await check_account(client, account, token)
        for sample in plan:
            if utc_now().date().isoformat() != args.utc_date:
                return
            provider = CloudflareProvider(client, account, token, profile=sample.definition)
            row = await attempt(sample, provider, old_engine)
            reason = stop_reason(row)
            row.update(utc_date=args.utc_date, finished_at=utc_now().isoformat(), stop_reason=reason)
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            stream.flush()
            print(sample.case, sample.group, sample.profile, row['common']['result'], row['common']['elapsed_ms'],
                  flush=True)
            if reason:
                return


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def first_day_winners(path, next_day=None, *, allow_dec5=False):
    rows = read_rows(path)
    winners = select_candidates(rows)
    days = {date.fromisoformat(row['utc_date']) for row in rows}
    requested = date.fromisoformat(next_day) if next_day is not None else None
    approved_same_day = allow_dec5 and requested == date(2026, 12, 5) and days == {requested}
    if len(days) != 1 or (requested is not None and max(days) >= requested and not approved_same_day):
        raise ValueError('phase two requires complete first-day evidence and a later UTC date')
    return winners


def summary(rows, plan):
    validate_sequence(rows, plan)
    phases = {}
    for block, group, profile in dict.fromkeys((s.block, s.group, s.profile) for s in plan):
        chosen = [row for row in rows if (row['block'], row['group'], row['profile']) == (block, group, profile)]
        phases[f'{block}/{group}/{profile}'] = {
            'planned': sum((s.block, s.group, s.profile) == (block, group, profile) for s in plan),
            'common': aggregate(chosen),
            **({'legacy_a': aggregate(chosen, 'legacy_a')} if profile == 'A' else {}),
        }
    return {'planned': len(plan), 'attempted': len(rows), 'unattempted': len(plan) - len(rows),
            'groups': phases, 'usage': neuron_totals(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('manifest', 'live', 'summary'))
    parser.add_argument('--phase', type=int, choices=(1, 2), required=True)
    parser.add_argument('--first-day', type=Path)
    parser.add_argument('--records', type=Path)
    parser.add_argument('--legacy-source', type=Path)
    parser.add_argument('--utc-date')
    parser.add_argument('--allow-same-day-2026-12-05', action='store_true', dest='allow_dec5',
                        help='allow the approved phase-two run on the first phase’s UTC date of 2026-12-05')
    parser.add_argument('--confirmed-free', action='store_true')
    parser.add_argument('--used-today', type=float)
    args = parser.parse_args()
    try:
        if args.phase == 2 and args.first_day is None:
            raise ValueError('phase two requires first-day records')
        winners = first_day_winners(args.first_day, args.utc_date, allow_dec5=args.allow_dec5) if args.phase == 2 else {}
        plan = phase_one() if args.phase == 1 else phase_two(winners)
        if args.mode == 'manifest':
            print(json.dumps(manifest(args.phase, plan), ensure_ascii=False, sort_keys=True, indent=2))
        elif args.mode == 'summary':
            rows = read_rows(args.records)
            result = summary(rows, plan)
            if len(rows) == len(plan):
                if args.phase == 1:
                    result['candidates'] = select_candidates(rows)
                else:
                    result['adopt_d'] = accept_combination(rows, winners)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            if args.records is None or args.legacy_source is None:
                raise ValueError('live requires a new records path and the pinned baseline source')
            can_start(args.phase, plan, args.utc_date, args.confirmed_free, args.used_today)
            pinned_engine = legacy_engine(args.legacy_source)
            with args.records.open('x', encoding='utf-8') as stream:
                asyncio.run(run(args.phase, plan, args, pinned_engine, stream))
    except (OSError, ValueError) as exc:
        if isinstance(exc, OSError):
            parser.exit(1, 'Cannot access the local experiment files.\n')
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
