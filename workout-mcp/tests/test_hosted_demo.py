import asyncio
import os
import unittest
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.auth.provider import AccessToken

ISSUER = 'https://identity.workout.test'
RESOURCE = 'https://workout.test/mcp'


class TestAccountTokens:
    async def verify_token(self, token):
        if token not in {'account-a', 'account-b', 'account-without-scope'}:
            return None
        scopes = [] if token == 'account-without-scope' else ['profile']
        return AccessToken(token=token, client_id='test-host', scopes=scopes, subject=token,
                           resource=RESOURCE, claims={'iss': ISSUER})


@unittest.skipUnless(os.getenv('WORKOUT_TEST_POSTGRES_DSN'), 'requires isolated test Postgres')
class HostedDemoTest(unittest.TestCase):
    def test_authentication_and_private_drafts_across_instances(self):
        from app import create_app

        dsn = os.environ['WORKOUT_TEST_POSTGRES_DSN']
        test_id = uuid4().hex
        draft_id = f'test:PUSH A:{test_id}'
        draft = {
            'routine': 'PUSH A',
            'date': '2026-11-27',
            'records': [
                {'name': '바벨 인클라인 벤치프레스', 'sets': [{'weight': '47.5', 'reps': '9'}]},
                {'name': '체스트프레스', 'sets': [{'weight': '32.5', 'reps': '13'}]},
            ],
        }

        class ScopedTestTokens(TestAccountTokens):
            async def verify_token(self, raw):
                verified = await super().verify_token(raw)
                if verified:
                    verified.subject = f'{test_id}:{verified.subject}'
                return verified

        @asynccontextmanager
        async def visit():
            app = create_app(dsn, issuer=ISSUER, resource_url=RESOURCE, token_verifier=ScopedTestTokens())
            async with app.router.lifespan_context(app):
                yield httpx.ASGITransport(app=app)

        @asynccontextmanager
        async def account(transport, token):
            async with httpx.AsyncClient(
                transport=transport, headers={'Authorization': f'Bearer {token}'},
            ) as http:
                async with streamable_http_client(RESOURCE, http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as client:
                        await client.initialize()
                        yield client

        async def call(client, tool, **arguments):
            result = await client.call_tool(tool, arguments)
            self.assertFalse(result.isError)
            return result.structuredContent

        async def exercise():
            async with visit() as transport:
                async with httpx.AsyncClient(transport=transport) as http:
                    for headers in ({}, {'Authorization': 'Bearer unknown'}):
                        denied = await http.post(RESOURCE, headers=headers, json={})
                        self.assertEqual(denied.status_code, 401)
                        self.assertIn('/.well-known/oauth-protected-resource/mcp', denied.headers['WWW-Authenticate'])
                    self.assertEqual(denied.headers['cache-control'], 'no-store')
                    denied = await http.post(RESOURCE, headers={
                        'Authorization': 'Bearer account-without-scope',
                    }, json={})
                    self.assertEqual(denied.status_code, 403)
                    metadata = await http.get('https://workout.test/.well-known/oauth-protected-resource/mcp')
                    self.assertEqual(metadata.json()['resource'], RESOURCE)
                    self.assertEqual(metadata.json()['authorization_servers'], [ISSUER])

                async with account(transport, 'account-a') as client:
                    tools = {tool.name for tool in (await client.list_tools()).tools}
                    self.assertEqual(tools, {
                        'open_workout', 'get_routine', 'get_draft', 'save_draft', 'prepare_save', 'commit_save',
                        'list_routines', 'propose_routine_change', 'apply_routine_change', 'get_progress',
                    })
                    resource = await client.read_resource('ui://workout/v1.html')
                    self.assertIn('운동 기록', resource.contents[0].text)
                    self.assertEqual((await call(client, 'open_workout', routine='PUSH A'))['mode'], 'neon-demo')
                    self.assertTrue((await call(client, 'get_routine', routine='PUSH A'))['source_verified'])

                    args = {'id': draft_id, 'revision': 0, 'data': draft}
                    self.assertEqual((await call(client, 'save_draft', **args))['revision'], 1)
                    self.assertEqual((await call(client, 'save_draft', **args))['revision'], 1)
                    stale = await call(client, 'save_draft', **{**args, 'data': {**draft, 'memo': 'stale'}})
                    self.assertEqual(stale['state'], 'error')
                    updated = await call(client, 'save_draft', **{
                        **args, 'revision': 1, 'data': {**draft, 'memo': 'second revision'},
                    })
                    self.assertEqual(updated['revision'], 2)

                    pending = await call(client, 'prepare_save', payload=draft)
                    self.assertEqual(pending['state'], 'prepared')
                    pending_token = pending['token']

                async with account(transport, 'account-b') as client:
                    blocked = await call(client, 'commit_save', token=pending_token)
                    self.assertEqual(blocked['state'], 'error')
                    history = await call(client, 'get_routine', routine='PUSH A')
                    self.assertIsNone(history['exercises'][0]['history'])
                    missing = await call(client, 'get_draft', id=draft_id)
                    self.assertIsNone(missing['data'])
                    self.assertEqual(missing['revision'], 0)
                    result = await call(client, 'save_draft', id=draft_id, revision=0, data={'memo': 'account-b'})
                    self.assertEqual(result['revision'], 1)

            async with visit() as transport:
                async with account(transport, 'account-a') as client:
                    committed = await call(client, 'commit_save', token=pending_token)
                    self.assertEqual(committed['state'], 'verified')
                    self.assertEqual(await call(client, 'commit_save', token=pending_token), committed)
                    duplicate = await call(client, 'prepare_save', payload=draft)
                    self.assertEqual(duplicate['state'], 'duplicate')
                    history = await call(client, 'get_routine', routine='PUSH A')
                    recent = {item['name']: item['history'] for item in history['exercises']}
                    self.assertEqual(recent['바벨 인클라인 벤치프레스']['weight'], '47.5')
                    self.assertEqual(recent['체스트프레스']['reps'], [13])
                    restored = await call(client, 'get_draft', id=draft_id)
                    self.assertEqual(restored['revision'], 2)
                    self.assertEqual(restored['data'], {**draft, 'memo': 'second revision'})
                async with account(transport, 'account-b') as client:
                    restored = await call(client, 'get_draft', id=draft_id)
                    self.assertEqual(restored['data'], {'memo': 'account-b'})
                    history = await call(client, 'get_routine', routine='PUSH A')
                    self.assertIsNone(history['exercises'][0]['history'])

        asyncio.run(exercise())
