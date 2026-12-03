import asyncio
import base64
import os
import time
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.server.auth.provider import AccessToken

from backend.web import SessionTokenVerifier, publishable_key_for

ISSUER = 'https://example-test.clerk.accounts.dev'
RESOURCE = 'https://workout.test/mcp'
ORIGIN = 'https://workout.test'


class FakeSessions:
    """Web session tokens: 'web-<subject>' signs in as <subject>."""

    def verify(self, token):
        if not token.startswith('web-'):
            return None
        return AccessToken(token=token, client_id='workout-web', scopes=[], subject=token[4:], claims={'iss': ISSUER})


class FakeOAuth:
    """ChatGPT OAuth tokens: 'oauth-<subject>' signs in as <subject>."""

    async def verify_token(self, token):
        if not token.startswith('oauth-'):
            return None
        return AccessToken(token=token, client_id='chatgpt', scopes=['profile'], subject=token[6:],
                           resource=RESOURCE, claims={'iss': ISSUER})


def make_app(dsn=None):
    from app import create_app
    return create_app(dsn, issuer=ISSUER, resource_url=RESOURCE, token_verifier=FakeOAuth(),
                      session_verifier=FakeSessions(), publishable_key='pk_test_example')


class PublishableKeyTest(unittest.TestCase):
    def test_development_key_comes_from_frontend_api_host(self):
        encoded = publishable_key_for(ISSUER).removeprefix('pk_test_')
        self.assertEqual(base64.b64decode(encoded + '=' * (-len(encoded) % 4)).decode(),
                         'example-test.clerk.accounts.dev$')
        self.assertIsNone(publishable_key_for('https://clerk.example.com'))


class SessionTokenVerifierTest(unittest.TestCase):
    def setUp(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        keys = Mock()
        keys.get_signing_key_from_jwt.return_value = SimpleNamespace(key=self.key.public_key())
        self.verifier = SessionTokenVerifier(ISSUER, [ORIGIN], keys)
        now = int(time.time())
        self.claims = {'iss': ISSUER, 'sub': 'user_1', 'azp': ORIGIN, 'iat': now, 'nbf': now - 5,
                       'exp': now + 60, 'sid': 'sess_1', 'v': 2}

    def token(self, key=None, **changes):
        return jwt.encode({**self.claims, **changes}, key or self.key, algorithm='RS256')

    def test_accepts_current_token_from_this_origin(self):
        user = self.verifier.verify(self.token())
        self.assertEqual((user.subject, user.claims['iss']), ('user_1', ISSUER))

    def test_requires_browser_session_identity_and_separates_audiences(self):
        for missing in ('azp', 'sid'):
            claims = {name: value for name, value in self.claims.items() if name != missing}
            self.assertTrue(self.verifier.verify(jwt.encode(claims, self.key, algorithm='RS256')) is None)
        for changed in ({'sid': ''}, {'azp': [ORIGIN]}, {'aud': RESOURCE}, {'client_id': 'oauth-client'}):
            with self.subTest(changed=changed):
                self.assertTrue(self.verifier.verify(self.token(**changed)) is None)
        configured = SessionTokenVerifier(ISSUER, [ORIGIN], self.verifier.keys, audience='workout-web')
        self.assertIsNotNone(configured.verify(self.token(aud='workout-web')))
        self.assertIsNone(configured.verify(self.token(aud=RESOURCE)))
        self.assertIsNone(configured.verify(self.token()))

    def test_rejects_other_origins_issuers_and_stale_tokens(self):
        now = int(time.time())
        for changed in ({'azp': 'https://evil.test'}, {'azp': 'chatgpt-client'}, {'iss': 'https://other.test'},
                        {'exp': now - 10}, {'nbf': now + 600}, {'sub': ''}, {'sts': 'pending'}):
            with self.subTest(changed=changed):
                self.assertIsNone(self.verifier.verify(self.token(**changed)))
        untrusted = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.assertIsNone(self.verifier.verify(self.token(key=untrusted)))
        self.assertIsNone(self.verifier.verify('not-a-jwt'))


class WebRoutesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # No database here: the account has not changed its routines, so the defaults apply.
        from backend import routines
        from backend.neon_service import NeonWorkoutService
        stub = patch.object(NeonWorkoutService, 'routines', return_value=routines.default_internal())
        stub.start()
        self.addCleanup(stub.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=make_app()), base_url=ORIGIN)

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_page_manifest_and_icons(self):
        self.assertEqual((await self.client.get('/')).headers['location'], '/app')
        page = await self.client.get('/app')
        self.assertEqual(page.status_code, 200)
        for part in ('data-clerk-publishable-key="pk_test_example"', f'{ISSUER}/npm/@clerk/clerk-js@6.48.1/',
                     f'{ISSUER}/npm/@clerk/ui@1.46.0/', 'window.workoutWeb', 'rel="manifest"', 'id="prepare"'):
            self.assertIn(part, page.text)
        self.assertEqual(page.headers['content-security-policy'], "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        manifest = (await self.client.get('/manifest.webmanifest')).json()
        self.assertEqual((manifest['start_url'], manifest['display']), ('/app', 'standalone'))
        icon = await self.client.get('/icon-512.png?path=/etc/passwd')
        self.assertEqual(icon.headers['content-type'], 'image/png')
        self.assertTrue(icon.content.startswith(b'\x89PNG'))

    async def test_tool_endpoint_requires_this_sites_login(self):
        body = {'name': 'open_workout', 'arguments': {}}
        for headers in ({}, {'Authorization': 'Bearer oauth-user_1'}, {'Authorization': 'Basic web-user_1'}):
            with self.subTest(headers=headers):
                self.assertEqual((await self.client.post('/api/tool', json=body, headers=headers)).status_code, 401)
        signed_in = {'Authorization': 'Bearer web-user_1'}
        other_site = await self.client.post('/api/tool', json=body, headers={**signed_in, 'Origin': 'https://evil.test'})
        self.assertEqual(other_site.status_code, 403)
        unknown = await self.client.post('/api/tool', json={'name': 'drop_everything'}, headers=signed_in)
        self.assertEqual(unknown.status_code, 400)
        opened = await self.client.post('/api/tool', json=body, headers={**signed_in, 'Origin': ORIGIN})
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.json()['structuredContent']['mode'], 'neon-demo')
        bad_args = await self.client.post('/api/tool', json={'name': 'get_draft', 'arguments': {'nope': 1}}, headers=signed_in)
        self.assertEqual(bad_args.json()['structuredContent']['state'], 'error')
        self.assertEqual((await self.client.post(RESOURCE, json={})).status_code, 401)

    async def test_stream_limit_and_unexpected_errors_are_safe(self):
        from backend.neon_service import NeonWorkoutService
        from backend.web import MAX_BODY

        async def chunks():
            yield b' ' * MAX_BODY
            yield b' '
            self.fail('Oversized request should never drain the remaining stream')

        signed_in = {'Authorization': 'Bearer web-user_1'}
        response = await self.client.post('/api/tool', content=chunks(), headers=signed_in)
        self.assertEqual(response.status_code, 413)
        with patch.object(NeonWorkoutService, 'open', side_effect=RuntimeError('private test marker')):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=make_app()), base_url=ORIGIN) as client:
                failed = await client.post('/api/tool', headers=signed_in, json={'name': 'open_workout'})
        self.assertEqual(failed.json()['structuredContent']['state'], 'error')
        self.assertNotIn('private test marker', failed.text)


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class SharedAccountTest(unittest.TestCase):
    def test_web_and_chatgpt_see_the_same_records(self):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        subject = f'user_{uuid4().hex}'
        draft_id = f'v1:PULL A:{uuid4().hex}'

        async def exercise():
            app = make_app(os.environ['WORKOUT_TEST_POSTGRES_DSN'])
            async with app.router.lifespan_context(app):
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as web:
                    saved = await web.post('/api/tool', headers={'Authorization': f'Bearer web-{subject}'}, json={
                        'name': 'save_draft', 'arguments': {'id': draft_id, 'revision': 0, 'data': {'memo': 'from web'}}})
                    self.assertEqual(saved.json()['structuredContent']['revision'], 1)
                    stranger = await web.post('/api/tool', headers={'Authorization': 'Bearer web-someone_else'},
                                              json={'name': 'get_draft', 'arguments': {'id': draft_id}})
                    self.assertIsNone(stranger.json()['structuredContent']['data'])

                @asynccontextmanager
                async def chatgpt():
                    async with httpx.AsyncClient(transport=transport, headers={'Authorization': f'Bearer oauth-{subject}'}) as http:
                        async with streamable_http_client(RESOURCE, http_client=http) as (read, write, _):
                            async with ClientSession(read, write) as session:
                                await session.initialize()
                                yield session

                async with chatgpt() as session:
                    result = await session.call_tool('get_draft', {'id': draft_id})
                    self.assertEqual(result.structuredContent['data'], {'memo': 'from web'})

        asyncio.run(exercise())

    def test_progress_is_read_only_and_matches_between_web_and_chatgpt(self):
        from backend.postgres_store import PostgresWorkoutStore, owner_for
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        subject = f'user_{uuid4().hex}'
        other = f'user_{uuid4().hex}'
        dsn = os.environ['WORKOUT_TEST_POSTGRES_DSN']
        store = PostgresWorkoutStore(dsn)
        owner = owner_for(ISSUER, subject)
        name = '티바로우'
        payload = {'routine': 'PULL A', 'date': '2026-11-25', 'records': [
            {'name': name, 'sets': [{'weight': '30', 'reps': '10', 'unit': 'kg'}] * 3},
        ]}

        def snapshot():
            with store.connect() as conn:
                return (
                    conn.execute('SELECT * FROM workout_private_records WHERE owner=%s ORDER BY workout_date, exercise',
                                 (owner,)).fetchall(),
                    conn.execute('SELECT * FROM workout_private_drafts WHERE owner=%s ORDER BY id',
                                 (owner,)).fetchall(),
                    conn.execute('SELECT * FROM workout_private_confirmations WHERE owner=%s ORDER BY token',
                                 (owner,)).fetchall(),
                )

        @asynccontextmanager
        async def chatgpt(transport, account):
            headers = {'Authorization': f'Bearer oauth-{account}'}
            async with httpx.AsyncClient(transport=transport, headers=headers) as http:
                async with streamable_http_client(RESOURCE, http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        yield session

        async def exercise():
            app = make_app(dsn)
            async with app.router.lifespan_context(app):
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as web:
                    async def call(tool, arguments=None, account=subject):
                        headers = {'Authorization': f'Bearer web-{account}', 'Origin': ORIGIN}
                        response = await web.post('/api/tool', headers=headers, json={
                            'name': tool, 'arguments': arguments or {},
                        })
                        self.assertEqual(response.status_code, 200, response.text)
                        return response.json()['structuredContent']

                    prepared = await call('prepare_save', {'payload': payload})
                    self.assertEqual(prepared['state'], 'prepared')
                    committed = await call('commit_save', {'token': prepared['token']})
                    self.assertEqual(committed['state'], 'verified')
                    draft = {**payload, 'date': '2026-11-26', 'memo': 'synthetic draft'}
                    saved = await call('save_draft', {'id': 'v1:PULL A:2026-11-26', 'revision': 0, 'data': draft})
                    self.assertEqual(saved['revision'], 1)
                    pending = await call('prepare_save', {'payload': draft})
                    self.assertEqual(pending['state'], 'prepared')
                    before = snapshot()

                    denied = await web.post('/api/tool', json={'name': 'get_progress'})
                    self.assertEqual(denied.status_code, 401)
                    overview = await call('get_progress')
                    detail = await call('get_progress', {'exercise': name})
                    self.assertEqual(overview['exercises'][name]['spark'], [30])
                    self.assertNotIn('sessions', overview['exercises'][name])
                    self.assertEqual([item['total'] for item in detail['exercise']['sessions']], [30])
                    missing = await call('get_progress', {'exercise': '없는 종목'})
                    self.assertEqual(missing['state'], 'error')
                    stranger = await call('get_progress', {'exercise': name}, other)
                    self.assertEqual(stranger['exercise']['sessions'], [])

                    async with chatgpt(transport, subject) as session:
                        tool = next(t for t in (await session.list_tools()).tools if t.name == 'get_progress')
                        self.assertTrue(tool.annotations.readOnlyHint)
                        self.assertNotIn('ui', tool.meta or {})
                        self.assertIn('exercise', tool.inputSchema['properties'])
                        self.assertNotIn('exercise', tool.inputSchema.get('required', []))
                        all_result = await session.call_tool('get_progress', {})
                        self.assertEqual(all_result.structuredContent, overview)
                        one_result = await session.call_tool('get_progress', {'exercise': name})
                        self.assertEqual(one_result.structuredContent, detail)
                    async with chatgpt(transport, other) as session:
                        other_result = await session.call_tool('get_progress', {'exercise': name})
                        self.assertEqual(other_result.structuredContent, stranger)
                    self.assertEqual(snapshot(), before)

                    async with chatgpt(transport, subject) as session:
                        listed = (await session.call_tool('list_routines', {})).structuredContent
                        routine_id, exercise_name = 'PULL B', '하이로우'
                        configured = next(r for r in listed['routines'] if r['id'] == routine_id)
                        entry = next(e for e in configured['exercises'] if e['name'] == exercise_name)
                        configured['exercises'].append({**entry, 'name': '라이프 피트니스 하이로우'})
                        proposed = await session.call_tool('propose_routine_change', {'routines': listed['routines']})
                        self.assertEqual(proposed.structuredContent['state'], 'proposed')
                        self.assertTrue(any('라이프 피트니스' in line for line in proposed.structuredContent['lines']))
                        await session.call_tool('apply_routine_change', {'token': proposed.structuredContent['token']})

                        configured = next(r for r in proposed.structuredContent['routines'] if r['id'] == routine_id)
                        grouped = next(e for e in configured['exercises'] if e['name'] == exercise_name)
                        slot, option = grouped['slot_id'], grouped['default_equipment_id']
                        workout_date = '2026-11-29'
                        key = f'v1:{routine_id}:{workout_date}'
                        selection = uuid4().hex
                        sets = [{'id': uuid4().hex, 'weight': '25', 'reps': '9', 'unit': 'kg', 'active': True}]
                        draft_data = {'date': workout_date, 'routine': routine_id, 'records': [{
                            'name': exercise_name, 'slot_id': slot, 'selected_equipment_id': option,
                            'selection_id': selection, 'equipment_drafts': {option: {'done': True, 'sets': sets}},
                        }]}
                        await call('save_draft', {'id': key, 'revision': 0, 'data': draft_data})
                        workout = {**draft_data, 'draft': {'id': key, 'revision': 1}, 'records': [{
                            'name': exercise_name, 'slot_id': slot, 'equipment_id': option,
                            'selection_id': selection, 'sets': sets,
                        }]}
                        new_preview = await call('prepare_save', {'payload': workout})
                        cross_account = await call('commit_save', {'token': new_preview['token']}, other)
                        self.assertEqual(cross_account['state'], 'error')
                        confirmed = await session.call_tool('commit_save', {'token': new_preview['token']})
                        self.assertEqual(confirmed.structuredContent['state'], 'verified')
                        lookup = {'slot_id': slot, 'equipment_id': option}
                        from_web = await call('get_progress', lookup)
                        from_mcp = await session.call_tool('get_progress', lookup)
                        self.assertEqual(from_web, from_mcp.structuredContent)
                        self.assertEqual(from_web['exercise']['sessions'][0]['date'], workout_date)
                        self.assertEqual((await call('get_progress', lookup, other))['state'], 'error')

        asyncio.run(exercise())
