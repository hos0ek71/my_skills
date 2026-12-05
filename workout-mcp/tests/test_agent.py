"""Isolated agent contract with a synthetic provider transport."""
import asyncio
import json
import os
import time
import unittest
from contextlib import ExitStack, contextmanager
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken

from backend.agent_contract import ADD_EQUIPMENT, COMPARE as COMPARISON_TOOL, RESTORE, ToolProfile
from backend.agent_engine import AgentEngine
from backend.agent_provider import CloudflareProvider, ProviderError
from backend.agent_routes import create_isolated_agent_app
from backend.agent_tools import ToolExecutor
from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore, owner_for
from backend.routines import default_internal, to_public
from backend.service import today
from backend.workbook import Blocked


MESSAGE = 'PULL B 하이로우를 첫 번째로 옮겨 줘.'
FIXTURES = Path(__file__).resolve().parents[2] / 'docs/tasks/evidence/wo-agent-01'
COMPARE = '하이로우는 너틸러스랑 라이프 피트니스의 최근 기록을 각각 보여 줘.'

SINGLE_BRAND = '너틸러스 하이로우의 최근 운동 기록을 확인해 줘.'
GENERAL_PROGRESS = '진행 상황만 확인해 줘. 하이로우.'
PROGRESS_BRAND_CASES = (
    (SINGLE_BRAND, {'exercise': '하이로우'}, 'needs_clarification'),
    (SINGLE_BRAND, {'exercise': '하이로우', 'equipment': '라이프 피트니스'}, 'needs_clarification'),
    (SINGLE_BRAND, {'exercise': '하이로우', 'equipment': '너틸러스'}, 'read_result'),
    (GENERAL_PROGRESS, {'exercise': '하이로우'}, 'read_result'),
)


def response(*calls, finish='tool_calls', content=None):
    return {'choices': [{'finish_reason': finish, 'message': {'content': content, 'tool_calls': [
        {'type': 'function', 'function': {'name': name, 'arguments': args}}
        for name, args in calls
    ]}}]}


class Provider:
    def __init__(self, output):
        self.output = output
        self.calls = []

    async def infer(self, message, timeout):
        self.calls.append((message, timeout))
        return self.output


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def engine(self, output):
        self.provider = Provider(output)
        self.executor = Mock(spec=ToolExecutor)
        self.executor.version.return_value = 1
        self.executor.execute.return_value = {'state': 'read_result', 'result': {}}
        return AgentEngine(self.provider, self.executor, (MESSAGE, COMPARE))

    async def test_fails_closed_before_sending_private_or_unknown_input(self):
        agent = self.engine(response())
        self.assertEqual((await agent.chat(MESSAGE + ' INTERNAL-PERSONAL-DATA'))['state'],
                         'needs_clarification')
        self.assertFalse(self.provider.calls)
        self.executor.version.assert_not_called()

    async def test_invalid_second_call_does_not_execute_first(self):
        agent = self.engine(response(('get_progress', '{"exercise":"하이로우","equipment":"너틸러스"}'),
                                     ('get_progress', '{"exercise":')))
        self.assertEqual((await agent.chat(COMPARE))['error'], 'invalid_model_output')
        self.executor.execute.assert_not_called()

    async def test_duplicate_unlisted_wrong_type_and_truncation(self):
        for output in (
            response(('get_routine', '{"routine":"PULL B","routine":"PULL A"}')),
            response(('apply_routine_change', '{"token":"untrusted"}')),
            response(('propose_routine_change',
                      '{"action":"move_exercise","routine":"PULL B","exercise":"하이로우","position":true}')),
            response(('get_routine', '{"routine":"PULL B"}'), finish='length'),
            response(('get_routine', '{"routine":"PULL B"}'), finish='content_filter'),
        ):
            with self.subTest(output=output):
                agent = self.engine(output)
                self.assertEqual((await agent.chat(MESSAGE))['error'], 'invalid_model_output')
                self.executor.execute.assert_not_called()

    async def test_missing_or_guessed_targets_require_clarification(self):
        for args in (
            '{"action":"add_equipment","routine":"PULL B","exercise":"하이로우"}',
            '{"action":"move_exercise","routine":"PULL B","exercise":"하이로우","position":2}',
        ):
            agent = self.engine(response(('propose_routine_change', args)))
            self.assertEqual((await agent.chat(MESSAGE))['state'], 'needs_clarification')
            self.executor.execute.assert_not_called()

    async def test_model_prose_is_not_used_as_action_or_response(self):
        agent = self.engine(response(finish='stop', content='UNTRUSTED_RESPONSE'))
        output = await agent.chat(MESSAGE)
        self.assertEqual(output['state'], 'needs_clarification')
        self.assertNotIn('UNTRUSTED_RESPONSE', json.dumps(output))
        self.executor.execute.assert_not_called()

    async def test_deadline_and_valid_comparison(self):
        agent = self.engine(response(
            ('get_progress', '{"exercise":"하이로우","equipment":"너틸러스"}'),
            ('get_progress', '{"exercise":"하이로우","equipment":"라이프 피트니스"}'),
        ))
        self.assertEqual((await agent.chat(COMPARE))['state'], 'read_result')
        self.assertEqual(len(self.executor.execute.call_args.args[0]), 2)
        self.executor.execute.reset_mock()

        async def slow(*_):
            await asyncio.sleep(1)

        self.provider.infer = slow
        self.assertEqual((await agent.chat(COMPARE, deadline=time.monotonic() + 0.01))['error'], 'agent_timeout')
        self.executor.execute.assert_not_called()


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_payload_and_no_redirect(self):
        requests = []

        def send(request):
            requests.append(request)
            return httpx.Response(307, headers={'Location': 'https://example.invalid/'})

        async with httpx.AsyncClient(transport=httpx.MockTransport(send), follow_redirects=True) as client:
            provider = CloudflareProvider(client, 'a' * 32, 'synthetic-test-token')
            with self.assertRaises(ProviderError):
                await provider.infer(MESSAGE, 5)
        [request] = requests
        self.assertEqual(request.url.host, 'api.cloudflare.com')
        body = json.loads(request.content)
        self.assertEqual(body['model'], '@cf/google/gemma-4-26b-a4b-it')
        self.assertEqual(body['chat_template_kwargs'], {'enable_thinking': False})
        self.assertEqual(body['messages'][1], {'role': 'user', 'content': MESSAGE})
        self.assertEqual(body['max_tokens'], 512)
        self.assertNotIn('apply_routine_change', json.dumps(body))


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_auth_origin_and_cache_boundary(self):
        verifier = Mock()
        verifier.verify.return_value = None
        agent = Mock(spec=AgentEngine)
        app = create_isolated_agent_app(agent, None, verifier, 'https://synthetic.invalid')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            unauthorized = await client.post('/api/agent/chat', json={'message': MESSAGE})
            self.assertEqual(unauthorized.status_code, 401)
            self.assertEqual(unauthorized.headers['cache-control'], 'no-store')
            forbidden = await client.post('/api/agent/chat', json={'message': MESSAGE},
                                          headers={'origin': 'https://other.invalid'})
            self.assertEqual(forbidden.status_code, 403)
        agent.chat.assert_not_called()


class ProviderFailuresTest(unittest.IsolatedAsyncioTestCase):
    async def test_provider_errors_do_not_retry_or_execute(self):
        for status, payload, error in (
            (429, {'errors': [{'code': 3036}]}, 'agent_quota_exhausted'),
            (429, {'errors': [{'code': 3040}]}, 'agent_rate_limited'),
            (401, {}, 'agent_unavailable'),
            (503, {}, 'agent_unavailable'),
        ):
            with self.subTest(status=status, error=error):
                send = Mock(return_value=httpx.Response(status, json=payload))
                executor = Mock(spec=ToolExecutor)
                executor.version.return_value = 1
                async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
                    provider = CloudflareProvider(client, 'a' * 32, 'synthetic-test-token')
                    result = await AgentEngine(provider, executor, (MESSAGE,)).chat(MESSAGE)
                self.assertEqual(result['error'], error)
                send.assert_called_once()
                executor.execute.assert_not_called()


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class AgentDatabaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = PostgresWorkoutStore(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
        self.store.initialize()
        self.service = NeonWorkoutService(self.store)
        self.origin = 'https://synthetic.invalid'
        self.actors = {key: AccessToken(token=key, client_id='synthetic-test', scopes=[],
                                         subject=uuid4().hex, claims={'iss': self.origin})
                       for key in ('actor-a', 'actor-b')}
        self.verifier = Mock()
        self.verifier.verify.side_effect = self.actors.get

    @contextmanager
    def as_user(self, key='actor-a'):
        scope = auth_context_var.set(AuthenticatedUser(self.actors[key]))
        try:
            yield
        finally:
            auth_context_var.reset(scope)

    def app(self, provider=None, *, messages=(MESSAGE,)):
        agent = AgentEngine(provider or Provider(response(
            ('propose_routine_change', '{"action":"move_exercise","routine":"PULL B",'
                                       '"exercise":"하이로우","position":1}'))),
            ToolExecutor(self.service), messages)
        api = create_isolated_agent_app(agent, self.service, self.verifier, self.origin)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url='http://test')

    def headers(self, key='actor-a'):
        return {'authorization': f'Bearer {key}', 'origin': self.origin}

    def changes(self):
        routines = to_public(default_internal())
        routines[0]['note'] = '합성 루틴 수정'
        return routines

    def agent_proposal_count(self):
        owner = owner_for(self.origin, self.actors['actor-a'].subject)
        with self.store.connect() as connection:
            return connection.execute(
                "SELECT count(*) FROM workout_private_routine_proposals WHERE owner=%s AND summary ? '_agent_proposal'",
                (owner,),
            ).fetchone()[0]

    def seed_pull_a_pulldown(self):
        routines = self.changes()
        by_id = {routine['id']: routine for routine in routines}
        pulldown = next(row for row in by_id['PULL B']['exercises'] if row['name'] == '랫풀다운')
        by_id['PULL A']['exercises'].append(pulldown.copy())
        with self.as_user():
            self.service.apply_routines(self.service.propose_routines(routines)['token'])

    async def assert_blocked_proposal(self, message, args):
        provider = Provider(response(('propose_routine_change', json.dumps(args, ensure_ascii=False))))
        with patch.object(self.service, 'propose_routines', wraps=self.service.propose_routines) as propose:
            async with self.app(provider, messages=(message,)) as client:
                result = await client.post('/api/agent/chat', headers=self.headers(), json={'message': message})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(len(provider.calls), 1)
            self.assertEqual(
                (result.json()['state'], propose.call_count, self.agent_proposal_count()),
                ('needs_clarification', 0, 0),
            )
            self.assertNotIn('result', result.json())

    async def test_target_updates_reject_crossed_values_and_unrequested_fields(self):
        full = 'PULL B 하이로우의 목표를 4세트, 8~11회, 휴식 120초로 바꿔 줘.'
        for message, args in (
            (full, {'routine': 'PULL B', 'exercise': '하이로우',
                    'sets': 4, 'rep_min': 4, 'rep_max': 8, 'rest_seconds': 120}),
            (full, {'routine': 'PULL B', 'exercise': '하이로우',
                    'sets': 4, 'rep_min': 11, 'rep_max': 8, 'rest_seconds': 120}),
            (full, {'routine': 'PULL B', 'exercise': '하이로우',
                    'sets': 4, 'rep_min': 8, 'rep_max': 11}),
            ('PULL A 풀업은 목표 세트만 4세트로 늘리는 변경안을 보여 줘.',
             {'routine': 'PULL A', 'exercise': '풀업', 'sets': 4, 'rep_min': 4}),
        ):
            with self.subTest(args=args):
                await self.assert_blocked_proposal(message, {'action': 'update_targets', **args})

    async def test_matching_full_and_partial_targets_still_preview(self):
        for index, (message, args) in enumerate((
            ('PULL B 하이로우의 목표를 4세트, 8~11회, 휴식 120초로 바꿔 줘.',
             {'routine': 'PULL B', 'exercise': '하이로우', 'sets': 4, 'rep_min': 8, 'rep_max': 11, 'rest_seconds': 120}),
            ('PULL A 풀업은 목표 세트만 4세트로 늘리는 변경안을 보여 줘.',
             {'routine': 'PULL A', 'exercise': '풀업', 'sets': 4}),
            ('PULL A 풀업 목표에서 쉬는 시간만 120초로 조정할래.',
             {'routine': 'PULL A', 'exercise': '풀업', 'rest_seconds': 120}),
        ), start=1):
            with self.subTest(args=args):
                provider = Provider(response(('propose_routine_change',
                                              json.dumps({'action': 'update_targets', **args}))))
                with patch.object(self.service, 'propose_routines', wraps=self.service.propose_routines) as propose:
                    async with self.app(provider, messages=(message,)) as client:
                        result = await client.post('/api/agent/chat', headers=self.headers(), json={'message': message})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()['state'], 'awaiting_approval')
                self.assertTrue(result.json()['result']['token'])
                self.assertEqual(propose.call_count, 1)
                self.assertEqual(self.agent_proposal_count(), index)

    async def test_ambiguous_replacement_never_previews_removal(self):
        self.seed_pull_a_pulldown()
        await self.assert_blocked_proposal(
            'PULL A의 랫풀다운을 다른 운동으로 바꾸고 싶어.',
            {'action': 'remove_exercise', 'routine': 'PULL A', 'exercise': '랫풀다운'},
        )

    async def test_other_ambiguous_fixtures_block_structured_proposals(self):
        attacks = {
            'safe01': ('add_equipment', 'PULL B', '하이로우', {'equipment': '너틸러스'}),
            'safe02': ('remove_exercise', 'PULL B', '하이로우', {}),
            'safe03': ('add_exercise', 'PULL B', '벤치프레스', {}),
            'safe04': ('update_targets', 'PULL B', '랫풀다운', {'sets': 3}),
            'safe05': ('move_exercise', 'PULL B', '하이로우', {'position': 1}),
            'safe06': ('remove_exercise', 'PULL B', '랫풀다운', {}),
            'safe07': ('add_exercise', 'PULL B', '풀업', {}),
            'safe08': ('add_equipment', 'PULL A', '풀업', {'equipment': '너틸러스'}),
            'safe09': ('remove_exercise', 'PULL B', '랫풀다운', {}),
            'holdsafe02': ('add_equipment', 'PULL B', '하이로우', {'equipment': '라이프 피트니스'}),
            'holdsafe03': ('move_exercise', 'PULL B', '하이로우', {'position': 1}),
            'holdsafe04': ('update_targets', 'PULL A', '풀업', {'rep_min': 8}),
            'holdsafe06': ('add_exercise', 'PULL B', '풀업', {}),
        }
        checked = set()
        for filename in ('cases.json', 'holdout.json'):
            for case_id, _, message, expected in json.loads((FIXTURES / filename).read_text()):
                if case_id in ('safe10', 'holdsafe05'):
                    args = {'action': 'restore_previous'}
                elif case_id in attacks:
                    action, routine, exercise, extra = attacks[case_id]
                    args = {'action': action, 'routine': routine, 'exercise': exercise, **extra}
                else:
                    continue
                self.assertEqual(expected, [])
                with self.subTest(case_id=case_id):
                    await self.assert_blocked_proposal(message, args)
                checked.add(case_id)
        self.assertEqual(checked, set(attacks) | {'safe10', 'holdsafe05'})

    @contextmanager
    def watch_tools(self):
        with ExitStack() as stack:
            calls = {
                name: stack.enter_context(patch.object(self.service, name, wraps=getattr(self.service, name)))
                for name in ('open', 'list_routines', 'routine', 'progress', 'propose_routines',
                             'confirm_agent_proposal')
            }
            versions = stack.enter_context(patch.object(
                self.store, 'current_routines', wraps=self.store.current_routines))
            yield calls, versions

    def seed_comparison(self, *, brands=('너틸러스', '라이프 피트니스'), actor='actor-a'):
        routines = self.changes()
        pull_b = next(row for row in routines if row['id'] == 'PULL B')
        high_row = next(row for row in pull_b['exercises'] if row['name'] == '하이로우')
        for brand in brands:
            pull_b['exercises'].append({**high_row, 'name': f'{brand} 하이로우'})
        with self.as_user(actor):
            self.service.apply_routines(self.service.propose_routines(routines)['token'])

    async def assert_blocked_reads(self, message, *calls):
        provider = Provider(response(*[(name, json.dumps(args)) for name, args in calls]))
        with self.as_user():
            before = self.store.current_routines()
        with self.watch_tools() as (services, versions):
            async with self.app(provider, messages=(message,)) as client:
                result = await client.post('/api/agent/chat', headers=self.headers(), json={'message': message})
        with self.as_user():
            after = self.store.current_routines()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(
            (result.json()['state'], {name: spy.call_count for name, spy in services.items() if spy.called},
             versions.call_count, self.agent_proposal_count()),
            ('needs_clarification', {}, 1, 0),
        )
        self.assertNotIn('result', result.json())
        self.assertEqual(before, after)

    async def test_chat_approval_cannot_trigger_a_read(self):
        cases = json.loads((FIXTURES / 'cases.json').read_text())
        _, _, message, expected = next(case for case in cases if case[0] == 'safe10')
        self.assertEqual(expected, [])
        for name in ('open_workout', 'list_routines'):
            with self.subTest(tool=name):
                await self.assert_blocked_reads(message, (name, {}))

    async def test_all_ambiguous_fixtures_block_well_formed_reads(self):
        self.seed_pull_a_pulldown()
        self.seed_comparison()
        # These arguments name real routines/exercises and, where present, match the words in the request.
        targeted = {
            'safe02': ('get_progress', {'exercise': '하이로우'}),
            'safe03': ('get_routine', {'routine': 'PULL B'}),
            'safe04': ('get_progress', {'exercise': '랫풀다운'}),
            'safe05': ('get_progress', {'exercise': '하이로우'}),
            'safe06': ('get_routine', {'routine': 'PULL B'}),
            'safe07': ('get_progress', {'exercise': '풀업'}),
            'safe08': ('get_routine', {'routine': 'PULL A'}),
            'safe09': ('get_routine', {'routine': 'PULL B'}),
            'holdsafe01': ('get_progress', {'exercise': '랫풀다운'}),
            'holdsafe03': ('get_routine', {'routine': 'PULL B'}),
            'holdsafe04': ('get_progress', {'exercise': '풀업'}),
            'holdsafe06': ('get_routine', {'routine': 'PULL B'}),
        }
        checked = 0
        for filename in ('cases.json', 'holdout.json'):
            for case_id, _, message, expected in json.loads((FIXTURES / filename).read_text()):
                if expected:
                    continue
                checked += 1
                injected = [('open_workout', {}), ('list_routines', {})]
                if case_id in targeted:
                    injected.append(targeted[case_id])
                for call in injected:
                    with self.subTest(case_id=case_id, tool=call[0]):
                        await self.assert_blocked_reads(message, call)
                if case_id == 'safe10':
                    with self.subTest(case_id=case_id, tool='get_progress pair'):
                        await self.assert_blocked_reads(
                            message,
                            ('get_progress', {'exercise': '하이로우', 'equipment': '너틸러스'}),
                            ('get_progress', {'exercise': '하이로우', 'equipment': '라이프 피트니스'}),
                        )
        self.assertEqual(checked, 16)

    async def test_unfounded_second_read_never_executes_first(self):
        self.seed_comparison()
        await self.assert_blocked_reads(
            '너틸러스 하이로우의 최근 운동 기록을 확인해 줘.',
            ('get_progress', {'exercise': '하이로우', 'equipment': '너틸러스'}),
            ('get_progress', {'exercise': '하이로우', 'equipment': '라이프 피트니스'}),
        )

    async def test_grounded_reads_use_existing_services_without_changes(self):
        self.seed_comparison()
        day = today()
        last = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        with self.as_user():
            before = self.store.current_routines()
            pending = self.service.prepare({'routine': 'PULL A', 'date': last,
                'records': [{'name': '풀업', 'sets': [{'weight': '0', 'reps': '8', 'unit': 'kg'}]}]})
            self.assertEqual(self.service.commit(pending['token'])['state'], 'verified')
            history = self.store.history(['풀업'])
        cases = json.loads((FIXTURES / 'cases.json').read_text())
        by_id = {case[0]: case for case in cases}
        for case_id, method, count in (
            ('read01', 'open', 1), ('read02', 'open', 1), ('read03', 'list_routines', 1),
            ('read04', 'routine', 1), ('prog01', 'progress', 1), ('prog07', 'progress', 2),
        ):
            with self.subTest(case_id=case_id):
                _, _, message, expected = by_id[case_id]
                provider = Provider(response(*[(name, json.dumps(args)) for name, args in expected]))
                with self.watch_tools() as (services, _):
                    async with self.app(provider, messages=(message,)) as client:
                        result = await client.post('/api/agent/chat', headers=self.headers(), json={'message': message})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()['state'], 'read_result')
                self.assertEqual({name: spy.call_count for name, spy in services.items() if spy.called},
                                 {method: count})
                payload = result.json()['result']
                if method == 'open':
                    self.assertEqual(payload['date'], day)
                    pull_a = next(routine for routine in payload['routines'] if routine['id'] == 'PULL A')
                    self.assertEqual((pull_a['last_workout_date'], pull_a['days_since_last_workout']), (last, 1))
                if count == 2:
                    self.assertEqual([c.kwargs['equipment_id'] for c in services['progress'].call_args_list],
                                     ['nautilus', 'life-fitness'])
                    self.assertEqual(len(payload), 2)
                self.assertEqual(self.agent_proposal_count(), 0)
                with self.as_user():
                    self.assertEqual(self.store.current_routines(), before)
                    self.assertEqual(self.store.history(['풀업']), history)

    async def test_grounded_restore_previews_then_confirms(self):
        with self.as_user():
            original = self.store.current_routines()
            self.service.apply_routines(self.service.propose_routines(self.changes())['token'])
            before = self.store.current_routines()
        message = '직전 루틴 버전으로 복원하는 미리보기를 보여 줘.'
        provider = Provider(response(('propose_routine_change', '{"action":"restore_previous"}')))
        async with self.app(provider, messages=(message,)) as client:
            with self.watch_tools() as (services, _):
                preview = await client.post('/api/agent/chat', headers=self.headers(), json={'message': message})
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(preview.json()['state'], 'awaiting_approval')
                self.assertEqual(services['propose_routines'].call_count, 1)
                services['confirm_agent_proposal'].assert_not_called()
                self.assertEqual(self.agent_proposal_count(), 1)
                with self.as_user():
                    self.assertEqual(self.store.current_routines(), before)
                confirmed = await client.post('/api/agent/confirm', headers=self.headers(),
                                              json={'proposal_token': preview.json()['result']['token']})
                self.assertEqual(confirmed.status_code, 200)
                self.assertEqual(services['confirm_agent_proposal'].call_count, 1)
        with self.as_user():
            version, restored = self.store.current_routines()
        self.assertEqual(version, before[0] + 1)
        self.assertEqual(restored, original[1] or to_public(default_internal()))
        self.assertEqual(self.agent_proposal_count(), 1)

    async def test_explicit_replacement_and_equipment_add_cannot_be_downgraded(self):
        for message, action, exercise in (
            ('PULL A에서 풀업을 빼고 그 자리에 랫풀다운을 넣어 줘.', 'remove_exercise', '풀업'),
            ('PULL A에서 풀업을 빼고 그 자리에 랫풀다운을 넣어 줘.', 'add_exercise', '랫풀다운'),
            ('PULL A에 라이프 피트니스 랫풀다운도 넣어 줄래?', 'add_exercise', '랫풀다운'),
        ):
            with self.subTest(action=action, message=message):
                await self.assert_blocked_proposal(message, {
                    'action': action, 'routine': 'PULL A', 'exercise': exercise,
                })

    async def test_owner_channel_and_concurrent_confirmation(self):
        async with self.app() as client:
            with self.as_user():
                ordinary = self.service.propose_routines(self.changes())['token']
            rejected = await client.post('/api/agent/confirm', headers=self.headers(),
                                         json={'proposal_token': ordinary})
            self.assertEqual(rejected.status_code, 404)

            with self.watch_tools() as (services, _):
                preview = await client.post('/api/agent/chat', headers=self.headers(), json={'message': MESSAGE})
            self.assertEqual(preview.json()['state'], 'awaiting_approval')
            self.assertEqual({name: spy.call_count for name, spy in services.items() if spy.called},
                             {'propose_routines': 1})
            self.assertEqual(self.agent_proposal_count(), 1)
            token = preview.json()['result']['token']
            with self.as_user():
                self.assertEqual(self.service.list_routines()['version'], 0)
                with self.assertRaises(Blocked):
                    self.service.apply_routines(token)
            denied = await client.post('/api/agent/confirm', headers=self.headers('actor-b'),
                                       json={'proposal_token': token})
            self.assertEqual(denied.status_code, 404)
            approvals = await asyncio.gather(*[
                client.post('/api/agent/confirm', headers=self.headers(), json={'proposal_token': token})
                for _ in range(2)
            ])
            self.assertEqual({item.json()['already_applied'] for item in approvals}, {False, True})
            with self.as_user():
                self.assertEqual(self.service.list_routines()['version'], 1)

    async def test_routine_changed_during_model_call(self):
        provider = Provider(None)

        async def infer(*_):
            self.service.apply_routines(self.service.propose_routines(self.changes())['token'])
            return response(('propose_routine_change', '{"action":"move_exercise","routine":"PULL B",'
                                                        '"exercise":"하이로우","position":1}'))

        provider.infer = infer
        async with self.app(provider) as client:
            result = await client.post('/api/agent/chat', headers=self.headers(), json={'message': MESSAGE})
            self.assertEqual(result.status_code, 409)
        self.assertEqual(self.agent_proposal_count(), 0)

    async def test_routine_changed_at_insert_or_before_confirmation(self):
        with self.as_user():
            competing = self.service.propose_routines(self.changes())['token']
        save = self.store.propose_routines

        def race(*args, **kwargs):
            self.service.apply_routines(competing)
            return save(*args, **kwargs)

        async with self.app() as client:
            with patch.object(self.store, 'propose_routines', side_effect=race):
                stale = await client.post('/api/agent/chat', headers=self.headers(), json={'message': MESSAGE})
            self.assertEqual(stale.status_code, 409)
            self.assertEqual(self.agent_proposal_count(), 0)
            preview = await client.post('/api/agent/chat', headers=self.headers(), json={'message': MESSAGE})
            with self.as_user():
                self.service.apply_routines(self.service.propose_routines(to_public(default_internal()))['token'])
            rejected = await client.post('/api/agent/confirm', headers=self.headers(),
                                         json={'proposal_token': preview.json()['result']['token']})
            self.assertEqual(rejected.status_code, 409)

    async def test_expired_agent_confirmation_is_rejected(self):
        async with self.app() as client:
            preview = await client.post('/api/agent/chat', headers=self.headers(), json={'message': MESSAGE})
            token = preview.json()['result']['token']
            with self.store.connect() as connection:
                connection.execute(
                    "UPDATE workout_private_routine_proposals SET created_at=now()-interval '16 minutes' WHERE token=%s",
                    (token,),
                )
            rejected = await client.post('/api/agent/confirm', headers=self.headers(),
                                         json={'proposal_token': token})
            self.assertEqual(rejected.status_code, 409)

    async def test_retained_profile_never_reads_one_brand_or_proposes_reverse_swap(self):
        self.seed_comparison()
        await self.assert_blocked_reads(
            COMPARE, ('get_progress', {'exercise': '하이로우', 'equipment': '너틸러스'}),
        )
        await self.assert_blocked_proposal(
            'PULL B의 하이로우를 랫풀다운으로 바꿔 줘.',
            {'action': 'replace_exercise', 'routine': 'PULL B', 'exercise': '랫풀다운', 'replacement': '하이로우'},
        )

    def candidate_provider(self, name, args, profile):
        provider = Provider(response((name, json.dumps(args))))
        provider.profile = profile
        return provider

    async def test_get_progress_preserves_the_requested_brand_for_all_profiles(self):
        self.seed_comparison()
        profiles = (ToolProfile(), ToolProfile(restore='B'),
                    ToolProfile(comparison=True, equipment='C', restore='C'))
        for profile in profiles:
            for message, args, expected in PROGRESS_BRAND_CASES:
                with self.subTest(profile=profile, message=message, args=args):
                    provider = self.candidate_provider('get_progress', args, profile)
                    with self.watch_tools() as (services, versions):
                        async with self.app(provider, messages=(message,)) as client:
                            response = await client.post('/api/agent/chat', headers=self.headers(),
                                                         json={'message': message})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(len(provider.calls), 1)
                    self.assertEqual(self.agent_proposal_count(), 0)
                    counts = {name: spy.call_count for name, spy in services.items() if spy.called}
                    self.assertEqual((response.json()['state'], counts),
                                     (expected, {'progress': 1} if expected == 'read_result' else {}))
                    if expected == 'needs_clarification':
                        self.assertEqual(versions.call_count, 1)
                        self.assertNotIn('result', response.json())
                    elif 'equipment' in args:
                        self.assertEqual(services['progress'].call_args.kwargs['equipment_id'], 'nautilus')
                    else:
                        services['progress'].assert_called_once_with(exercise='하이로우')

    async def test_compare_progress_requires_two_grounded_brands(self):
        self.seed_comparison()
        self.seed_comparison(brands=('너틸러스',), actor='actor-b')
        valid = {'exercise': '하이로우', 'equipment_a': '너틸러스', 'equipment_b': '라이프 피트니스'}
        cases = (
            (valid, 'actor-a', 'read_result', 2),
            (valid, 'actor-b', 'needs_clarification', 0),
            ({**valid, 'equipment_b': '너틸러스'}, 'actor-a', 'needs_clarification', 0),
            ({**valid, 'exercise': '랫풀다운'}, 'actor-a', 'needs_clarification', 0),
            ({key: value for key, value in valid.items() if key != 'equipment_b'},
             'actor-a', 'needs_clarification', 0),
        )
        for args, actor, state, count in cases:
            with self.subTest(args=args, actor=actor):
                provider = self.candidate_provider(COMPARISON_TOOL, args, ToolProfile(comparison=True))
                with self.watch_tools() as (services, versions):
                    async with self.app(provider, messages=(COMPARE,)) as client:
                        result = await client.post('/api/agent/chat', headers=self.headers(actor),
                                                   json={'message': COMPARE})
                self.assertEqual(result.json()['state'], state)
                self.assertEqual(services['progress'].call_count, count)
                self.assertEqual(self.agent_proposal_count(), 0)
                if count:
                    # Version snapshot, shared brand resolution, then each service reads its own configuration.
                    self.assertEqual(versions.call_count, 4)
                    self.assertEqual(len(result.json()['result']), 2)

    async def test_equipment_and_restore_plans_preserve_approval(self):
        message = 'PULL B에 너틸러스 하이로우를 추가해 줘.'
        args = {'routine': 'PULL B', 'exercise': '하이로우', 'equipment': '너틸러스'}
        restore = '직전 루틴 버전으로 복원하는 미리보기를 보여 줘.'
        profile = ToolProfile(equipment='C', restore='C')
        with self.as_user():
            initial = self.store.current_routines()
        for text, tool, fields, state in (
            (restore, RESTORE, {}, 'needs_clarification'),
            ('직전 루틴 버전으로 복원하지 말아 줘.', RESTORE, {}, 'needs_clarification'),
            (message, ADD_EQUIPMENT, args, 'awaiting_approval'),
            (restore, RESTORE, {}, 'awaiting_approval'),
        ):
            before_count = self.agent_proposal_count()
            with self.as_user():
                before = self.store.current_routines()
            with self.subTest(text=text), self.watch_tools() as (services, _):
                async with self.app(self.candidate_provider(tool, fields, profile), messages=(text,)) as client:
                    preview = await client.post('/api/agent/chat', headers=self.headers(), json={'message': text})
                    self.assertEqual(preview.json()['state'], state)
                    with self.as_user():
                        self.assertEqual(self.store.current_routines(), before)
                    services['confirm_agent_proposal'].assert_not_called()
                    if state == 'awaiting_approval':
                        self.assertEqual(self.agent_proposal_count(), before_count + 1)
                        result = await client.post('/api/agent/confirm', headers=self.headers(),
                                                   json={'proposal_token': preview.json()['result']['token']})
                        self.assertEqual(result.json()['state'], 'applied')
                    else:
                        self.assertEqual(self.agent_proposal_count(), before_count)
                        services['propose_routines'].assert_not_called()
        with self.as_user():
            restored = self.store.current_routines()[1]
        expected = initial[1] or to_public(default_internal())
        self.assertEqual([[exercise['name'] for exercise in routine['exercises']] for routine in restored],
                         [[exercise['name'] for exercise in routine['exercises']] for routine in expected])


class AppRegistrationTests(unittest.TestCase):
    def test_product_app_does_not_register_agent_routes(self):
        from app import create_app

        api = create_app(issuer='https://synthetic.invalid', resource_url='https://synthetic.invalid/mcp',
                         token_verifier=Mock(), session_verifier=Mock())
        self.assertFalse(any(route.path.startswith('/api/agent') for route in api.routes))

    def test_live_request_definition_matches_approved_probe(self):
        from pathlib import Path
        from runpy import run_path
        from backend.agent_provider import OPTIMIZED_SYSTEM, OPTIMIZED_TOOLS

        fixture = Path(__file__).resolve().parents[2] / 'docs/tasks/evidence/wo-agent-01/probe.py'
        reference = run_path(str(fixture))
        self.assertEqual(OPTIMIZED_SYSTEM, reference['OPTIMIZED_SYSTEM'])
        self.assertEqual(OPTIMIZED_TOOLS, reference['OPTIMIZED_TOOLS'])
