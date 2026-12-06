"""HTTP contracts for the isolated workout review and shared confirmation."""
import asyncio
import os
from uuid import uuid4

import httpx
import pytest

from app import create_app, from_environment
from test_web import FakeOAuth, FakeSessions, ISSUER, RESOURCE, ORIGIN


def isolated_app(enabled):
    return create_app(os.environ.get('WORKOUT_TEST_POSTGRES_DSN'), issuer=ISSUER, resource_url=RESOURCE,
                      token_verifier=FakeOAuth(), session_verifier=FakeSessions(), publishable_key='pk_test_example',
                      review_enabled=enabled)


def test_review_only_app_routes_without_chat_provider():
    async def check():
        api = isolated_app(True)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url=ORIGIN) as client:
            page = await client.get('/app')
            assert '/routine-review.js' in page.text and '/agent-chat.js' not in page.text
            for path in ('/api/routine-review/analyze', '/api/agent/confirm'):
                res = await client.post(path, json={})
                assert res.status_code == 401 and res.headers['cache-control'] == 'no-store'
                assert (await client.post(path, headers={'origin':'https://elsewhere.invalid'}, json={})).status_code == 403
            assert (await client.post('/api/agent/chat', json={})).status_code == 404
            headers = {'authorization': 'Bearer web-fixture'}
            for data in ({'routine':'PUSH A','profile':{'goal':'invalid','priority':'balanced'}},
                         {'routine':'PUSH A','profile':{'goal':'strength','priority':'balanced','memo':'private'}},
                         {'routine':'PUSH A','profile':{'goal':'strength','priority':'balanced'},'owner':'other'}):
                assert (await client.post('/api/routine-review/analyze',json=data,headers=headers)).status_code == 400
            assert (await client.post('/api/routine-review/preview',headers=headers,
                                      json={'analysis_id':'a'*32,'selection_revision':True,'selected_ids':[]})).status_code == 400
            assert (await client.post('/api/routine-review/analyze',headers=headers,content='x')).status_code == 415
            assert (await client.post('/api/routine-review/analyze',headers={**headers,'content-type':'application/json'},
                                      content='x'*9000)).status_code == 413
    asyncio.run(check())


def test_review_disabled_by_default_and_on_production(monkeypatch):
    monkeypatch.setenv('VERCEL_ENV','production')
    monkeypatch.setenv('VERCEL_TARGET_ENV','production')
    monkeypatch.setenv('WORKOUT_ROUTINE_REVIEW_ENABLED','yes')
    monkeypatch.setenv('WORKOUT_OAUTH_ISSUER', ISSUER)
    monkeypatch.setenv('WORKOUT_MCP_RESOURCE_URL', RESOURCE)
    async def check():
        for api in (isolated_app(False), from_environment()):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url=ORIGIN) as client:
                assert '/routine-review.js' not in (await client.get('/app')).text
                assert (await client.post('/api/routine-review/analyze', json={})).status_code == 404
    asyncio.run(check())


@pytest.mark.skipif(not os.getenv('WORKOUT_TEST_POSTGRES_DSN'), reason='requires isolated PostgreSQL')
def test_analyze_in_product_app_without_model_or_token():
    async def check():
        api = isolated_app(True)
        async with api.router.lifespan_context(api):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url=ORIGIN,
                                         headers={'authorization':'Bearer web-'+uuid4().hex}) as client:
                res = await client.post('/api/routine-review/analyze',
                                        json={'routine':'PUSH A','profile':{'goal':'strength','priority':'balanced'}})
                assert res.status_code == 200, res.text
                data = res.json()
                assert data['source'] == 'local' and len(data['axes']) == 6 and 'token' not in data
                assert data['selection_revision'] == 0 and res.headers['cache-control'] == 'no-store'
    asyncio.run(check())
