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


@pytest.mark.skipif(not os.getenv('WORKOUT_TEST_POSTGRES_DSN'), reason='requires isolated PostgreSQL')
@pytest.mark.parametrize('chat,review', [(True, True), (True, False), (False, True), (False, False)])
@pytest.mark.parametrize('source', ['chat', 'review'])
def test_confirm_feature_activation_matrix(chat, review, source):
    check_feature_confirmation(chat, review, source)


@pytest.mark.skipif(not os.getenv('WORKOUT_TEST_POSTGRES_DSN'), reason='requires isolated PostgreSQL')
@pytest.mark.parametrize('source', ['review', 'chat', 'legacy', 'legacy_applied', 'mcp'])
def test_confirm_with_unavailable_review_and_older_proposals(source):
    check_feature_confirmation(True, True, source, schema_failure=True)


def check_feature_confirmation(chat, review, source, schema_failure=False):
    from contextlib import nullcontext
    from unittest.mock import patch

    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
    from backend.neon_service import NeonWorkoutService
    from backend.postgres_store import PostgresWorkoutStore, owner_key
    from backend.routine_review_service import RoutineReviewService

    dsn = os.environ['WORKOUT_TEST_POSTGRES_DSN']
    store = PostgresWorkoutStore(dsn)
    store.initialize()
    service = NeonWorkoutService(store)
    review_service = RoutineReviewService(service)
    review_service.initialize()
    bearer = 'web-' + uuid4().hex
    ctx = auth_context_var.set(AuthenticatedUser(FakeSessions().verify(bearer)))
    try:
        if source == 'review':
            report = review_service.analyze('PUSH B', {'goal':'strength', 'priority':'chest', 'weekly_plan':[]})
            proposal = review_service.preview(report['analysis_id'], [report['candidates'][0]['id']], 0)['result']
        else:
            public = service.list_routines()['routines']
            public[0]['label'] += ' fixture'
            proposal = service.propose_routines(public, expected_version=None if source == 'mcp' else 0)
        token = proposal['token']
        if source == 'legacy_applied':
            assert service.confirm_agent_proposal(token, active_sources={'chat'})['version'] == 1
        if source.startswith('legacy'):
            with store.connect() as conn:
                conn.execute("UPDATE workout_private_routine_proposals SET summary=summary-'_agent_source' "
                             "WHERE owner=%s AND token=%s", (owner_key(), token))

        api = create_app(dsn, issuer=ISSUER, resource_url=RESOURCE, token_verifier=FakeOAuth(),
                         session_verifier=FakeSessions(), agent_provider=object(), agent_public_messages=('fixture',),
                         agent_enabled=chat, review_enabled=review)
        allowed = (source == 'chat' and chat or source == 'review' and review and not schema_failure
                   or source == 'legacy_applied')
        async def visit():
            async with api.router.lifespan_context(api):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url=ORIGIN,
                                             headers={'Authorization':'Bearer '+bearer}) as client:
                    reply = await client.post('/api/agent/confirm', json={'proposal_token':token})
                    assert reply.status_code == (200 if allowed else 404)
                    if allowed:
                        assert reply.json()['already_applied'] is (source == 'legacy_applied')
                        replay = await client.post('/api/agent/confirm', json={'proposal_token':token})
                        assert replay.json()['already_applied']
        failure = patch.object(RoutineReviewService, 'initialize', side_effect=RuntimeError('fixture'))
        with failure if schema_failure else nullcontext():
            asyncio.run(visit())
        assert store.current_routines()[0] == int(allowed)
    finally:
        auth_context_var.reset(ctx)
