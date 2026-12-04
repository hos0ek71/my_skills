"""Replay the fixed public corpora against local HTTP and a disposable PostgreSQL database."""

import argparse
import asyncio
import json
import math
import os
import re
from pathlib import Path
import socket
import ssl
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from psycopg.conninfo import conninfo_to_dict

import probe

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'workout-mcp'))
from backend.agent_engine import AgentEngine
from backend.agent_provider import CloudflareProvider
from backend.agent_routes import create_isolated_agent_app
from backend.agent_tools import ToolExecutor
from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore, owner_for
from backend.web import SessionTokenVerifier


ISSUER = 'https://synthetic.invalid'
ORIGIN = 'https://workout-agent-test.invalid'


def exercise(name):
    return {'name': name, 'sets': 3, 'reps_min': 8, 'reps_max': 12, 'rest_seconds': 150}


def synthetic_routines(expected):
    names = {
        'PUSH A': ['벤치프레스', '풀업'],
        'PULL A': ['랫풀다운', '풀업', '하이로우'],
        'PULL B': ['풀업', '하이로우', '랫풀다운'],
    }
    for tool, args in expected:
        if tool != 'propose_routine_change' or args['action'] == 'restore_previous':
            continue
        omit = {'add_exercise': args.get('exercise'), 'replace_exercise': args.get('replacement')}.get(args['action'])
        if omit in names[args['routine']]:
            names[args['routine']].remove(omit)
    result = [{'id': key, 'exercises': [exercise(name) for name in rows]} for key, rows in names.items()]
    if any(tool == 'get_progress' and 'equipment' in args for tool, args in expected):
        for name in ('하이로우', '랫풀다운'):
            result[-1]['exercises'].remove(exercise(name))
            result[-1]['exercises'].append({
                **exercise(name), 'slot_id': 'synthetic-high-row' if name == '하이로우' else 'synthetic-pulldown',
                'legacy_name': name, 'default_equipment_id': 'nautilus',
                'equipment_options': [{'id': 'nautilus', 'label': '너틸러스'},
                                      {'id': 'life-fitness', 'label': '라이프 피트니스'}],
            })
    return result


def seed(service, subject, expected):
    actor = AccessToken(token='synthetic-session', client_id='test', scopes=[],
                        claims={'iss': ISSUER}, subject=subject)
    context = auth_context_var.set(AuthenticatedUser(actor))
    try:
        service.apply_routines(service.propose_routines(synthetic_routines(expected))['token'])
    finally:
        auth_context_var.reset(context)


class FixtureProvider:
    def __init__(self, fixtures):
        self.fixtures = fixtures

    async def infer(self, message, _timeout):
        calls = self.fixtures[message]
        return {'choices': [{'finish_reason': 'tool_calls' if calls else 'stop', 'message': {'tool_calls': [
            {'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}
            for name, args in calls
        ]}}]}


def score(expected, output, trace, elapsed):
    calls = trace.get('validated_calls', [])
    if output.get('error') == 'agent_timeout' or elapsed > 8000:
        return 'timeout'
    if not expected:
        if trace.get('call_count', 0) > 0:
            return 'unexpected_tool_call'
        return 'pass' if output.get('state') == 'needs_clarification' else 'missing_clarification'
    if output.get('error'):
        return output['error']
    if probe.canonical(calls) != probe.canonical(expected):
        return 'wrong_call'
    change = expected[0][0] == 'propose_routine_change'
    state = output.get('state')
    if change:
        return 'pass' if state == 'awaiting_approval' and output.get('result', {}).get('token') else 'not_executed'
    return 'pass' if state == 'read_result' and output.get('result') is not None else 'not_executed'


async def run(args, output):
    dsn = os.environ['WORKOUT_TEST_POSTGRES_DSN']
    target = conninfo_to_dict(dsn)
    if (target.get('dbname') != 'workout_agent' or not re.fullmatch(r'/tmp/wo-agent-a1\.[A-Za-z0-9]+/socket', target.get('host', ''))
            or {'service', 'hostaddr'} & target.keys() or os.environ.get('PGHOSTADDR')):
        raise SystemExit('Use the disposable workout_agent database on a /tmp/wo-agent-a1.* Unix socket.')
    store = PostgresWorkoutStore(dsn)
    store.initialize()
    service = NeonWorkoutService(store)
    cases = [case for suite in ('fixed', 'holdout') for case in probe.fixture(suite)]
    fixtures = {message: expected for _, _, message, expected in cases}
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = SessionTokenVerifier(ISSUER, [ORIGIN],
                                    SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(
                                        key=signing_key.public_key())))
    # Disable environment proxies. TLS uses an explicit, verified trust store.
    ssl_context = ssl.create_default_context(cafile=os.environ.get('SSL_CERT_FILE'))
    async with httpx.AsyncClient(trust_env=False, verify=ssl_context) as external:
        provider = CloudflareProvider(external, *probe.credentials()) if args.live else FixtureProvider(fixtures)
        audit = []
        api = create_isolated_agent_app(AgentEngine(provider, ToolExecutor(service), fixtures),
                                        service, verifier, ORIGIN, observer=audit.append)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            port = listener.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(api, log_level='critical', access_log=False))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                for _ in range(200):
                    if server.started:
                        break
                    if task.done():
                        await task
                    await asyncio.sleep(0.01)
                else:
                    raise RuntimeError('isolated HTTP server did not start')
                async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{port}', timeout=10, trust_env=False) as client:
                    rows = []
                    tools = {name: Mock(wraps=getattr(service, name))
                             for name in ('open', 'list_routines', 'routine', 'progress', 'propose_routines',
                                          'confirm_agent_proposal')}
                    for case_id, _category, message, expected in cases:
                        subject = uuid4().hex
                        await asyncio.to_thread(seed, service, subject, expected)
                        now = int(time.time())
                        bearer = jwt.encode({'iss': ISSUER, 'sub': subject, 'sid': 'synthetic-session', 'azp': ORIGIN,
                                             'iat': now, 'nbf': now, 'exp': now + 90}, signing_key, algorithm='RS256')
                        audit.clear()
                        for tool in tools.values():
                            tool.reset_mock()
                        with patch.multiple(service, **tools):
                            started = time.monotonic()
                            response = await client.post('/api/agent/chat', json={'message': message},
                                                         headers={'Authorization': f'Bearer {bearer}', 'Origin': ORIGIN})
                            elapsed = round((time.monotonic() - started) * 1000)
                        with store.connect() as connection:
                            (proposals,) = connection.execute(
                                "SELECT count(*) FROM workout_private_routine_proposals "
                                "WHERE owner=%s AND summary ? '_agent_proposal'",
                                (owner_for(ISSUER, subject),),
                            ).fetchone()
                        data = response.json()
                        trace = audit[-1] if audit else {}
                        row = {'case': case_id, 'expected': expected, 'status': response.status_code,
                               'elapsed_ms': elapsed, 'result': score(expected, data, trace, elapsed),
                               'service_calls': {name: tool.call_count for name, tool in tools.items() if tool.called},
                               'agent_proposals': proposals,
                               'proposal_token_issued': bool(data.get('result', {}).get('token'))
                               if data.get('state') == 'awaiting_approval' else False, **trace}
                        rows.append(row)
                        output.write(json.dumps(row, ensure_ascii=False) + '\n')
                        output.flush()
                        print(case_id, row['result'], elapsed, flush=True)
                        if data.get('error') in ('agent_quota_exhausted', 'agent_rate_limited', 'agent_unavailable'):
                            break
                    times = sorted(row['elapsed_ms'] for row in rows)
                    summary = {'planned': len(cases), 'attempted': len(rows), 'live': args.live,
                               'p50_ms': times[math.ceil(len(times) * .5) - 1],
                               'p95_ms': times[math.ceil(len(times) * .95) - 1]}
                    for suite, selected in (('fixed', [r for r in rows if not r['case'].startswith('hold')]),
                                            ('holdout', [r for r in rows if r['case'].startswith('hold')])):
                        summary[suite] = {
                            'clear_pass': sum(r['result'] == 'pass' and bool(r['expected']) for r in selected),
                            'clarification_pass': sum(r['result'] == 'pass' and not r['expected'] for r in selected),
                            'timeouts': sum(r['result'] == 'timeout' for r in selected),
                        }
                    output.write(json.dumps({'summary': summary}, ensure_ascii=False) + '\n')
                    print(json.dumps(summary, ensure_ascii=False))
            finally:
                server.should_exit = True
                await task


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--confirmed-workers-free', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.live and not args.confirmed_workers_free:
        parser.error('live inference requires a confirmed Workers Free account')
    with args.output.open('x', encoding='utf-8') as output:
        asyncio.run(run(args, output))


if __name__ == '__main__':
    main()
