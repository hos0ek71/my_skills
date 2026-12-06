"""Vercel ASGI entry point for the authenticated, per-account workout app."""

import logging
import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI
from jwt import PyJWKClient
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from backend.agent_engine import AgentEngine
from backend.agent_preview import (
    preview_audit, preview_provider, preview_resource, uses_preview_workout, valid_preview_services,
)
from backend.agent_public import public_message
from backend.agent_routes import add_agent_routes, add_confirm_route, agent_error
from backend.agent_tools import ToolExecutor
from backend.mcp_server import create_server
from backend.oauth import OAuthTokenVerifier
from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore
from backend.web import SessionTokenVerifier, add_web_routes, publishable_key_for


def create_app(dsn=None, *, issuer, resource_url, jwks_url=None, token_verifier=None,
               session_verifier=None, publishable_key=None, session_audience=None, equipment_read_only=False,
               agent_enabled=False, agent_provider=None, agent_public_messages=(),
               agent_public_lookup=None, agent_mode='synthetic', agent_observer=None, review_enabled=False):
    resource = urlsplit(resource_url)
    if (resource.scheme != 'https' or not resource.hostname or resource.path != '/mcp'
            or resource.username or resource.query or resource.fragment):
        raise ValueError('WORKOUT_MCP_RESOURCE_URL must be the public HTTPS /mcp URL')
    keys_url = jwks_url or issuer.rstrip('/') + '/.well-known/jwks.json'
    for url in (issuer, keys_url):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.fragment:
            raise ValueError('Workout OAuth issuer and JWKS must use HTTPS')
    origin = f'{resource.scheme}://{resource.netloc}'
    if session_audience == resource_url:
        raise ValueError('Workout browser and MCP audiences must be distinct')
    if token_verifier is None or session_verifier is None:
        keys = PyJWKClient(keys_url, timeout=5)
        token_verifier = token_verifier or OAuthTokenVerifier(issuer, resource_url, keys)
        # The web app's Clerk session tokens: same issuer and keys, issued to this origin only.
        session_verifier = session_verifier or SessionTokenVerifier(issuer, [origin], keys, audience=session_audience)
    store = PostgresWorkoutStore(dsn, equipment_read_only=equipment_read_only)
    service = NeonWorkoutService(store)
    chat_available = agent_enabled and agent_provider is not None and bool(agent_public_messages or agent_public_lookup)
    agent_host = resource.netloc if agent_mode == 'live' else None
    review = None
    if review_enabled:
        from backend.routine_review_routes import add_review_routes
        from backend.routine_review_service import RoutineReviewService
        review = RoutineReviewService(service)
    required_scopes = ['profile']
    mcp = create_server(
        service, token_verifier=token_verifier,
        auth=AuthSettings(
            issuer_url=issuer, resource_server_url=resource_url, required_scopes=required_scopes,
            validate_token_resource=True,
        ),
        transport_security=TransportSecuritySettings(
            allowed_hosts=[resource.netloc],
            allowed_origins=['https://chatgpt.com'],
        ),
    )
    mcp_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_):
        await run_in_threadpool(store.initialize)
        if review is not None:
            try:
                await run_in_threadpool(review.initialize)
                api.state.review_available = True
            except Exception:
                api.state.review_available = False
                logging.getLogger(__name__).warning('Routine review schema is unavailable')
        async with mcp.session_manager.run():
            yield

    api = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    api.state.review_available = review is not None

    @api.get('/.well-known/oauth-protected-resource/mcp')
    async def protected_resource():
        # The issuer in discovery must match the provider's metadata exactly.
        return {
            'resource': resource_url, 'authorization_servers': [issuer],
            'scopes_supported': required_scopes, 'bearer_methods_supported': ['header'],
        }

    @api.middleware('http')
    async def prevent_draft_caching(request, call_next):
        path = request.url.path
        review_path = path.startswith('/api/routine-review/')
        if review_path or path.startswith('/api/agent/'):
            if review_path and review is None:
                return agent_error('review_disabled', 404)
            review_confirm = path == '/api/agent/confirm' and review is not None
            if not review_path and not review_confirm and not chat_available:
                return (agent_error('agent_not_configured', 503) if agent_enabled else
                        agent_error('agent_disabled', 404))
            if agent_host and request.headers.get('host') != agent_host:
                return agent_error('invalid_origin', 403)
            if review_path and not api.state.review_available:
                return agent_error('review_unavailable', 503)
            try:
                response = await call_next(request)
            except Exception:
                return agent_error('review_unavailable' if review_path else 'agent_unavailable', 503)
            response.headers['Cache-Control'] = 'no-store'
            return response
        response = await call_next(request)
        if request.url.path == '/mcp':
            response.headers['Cache-Control'] = 'no-store'
        return response

    add_web_routes(
        api, service, issuer=issuer, origin=origin, verifier=session_verifier,
        publishable_key=publishable_key or publishable_key_for(issuer),
        agent_enabled=chat_available, agent_mode=agent_mode, agent_host=agent_host, review_enabled=review_enabled,
    )
    if chat_available:
        engine = AgentEngine(agent_provider, ToolExecutor(service), agent_public_messages,
                             public_lookup=agent_public_lookup)
        add_agent_routes(api, engine, service, session_verifier, origin, observer=agent_observer)
    if chat_available or review is not None:
        add_confirm_route(api, service, session_verifier, origin, chat_enabled=chat_available)
    if review is not None:
        add_review_routes(api, review, session_verifier, origin)
    api.mount('/', mcp_app)
    return api


def from_environment():
    enabled = os.getenv('WORKOUT_AGENT_ENABLED') == 'yes'
    if uses_preview_workout(os.environ):
        dsn = os.getenv('WORKOUT_AGENT_PREVIEW_DATABASE_URL', '')
        issuer = os.getenv('WORKOUT_AGENT_PREVIEW_CLERK_ISSUER', '')
        resource = preview_resource(os.environ)
        audience = os.getenv('WORKOUT_AGENT_PREVIEW_CLERK_AUDIENCE') or None
        if not resource or audience == resource or not valid_preview_services(dsn, issuer):
            return _unconfigured_workout(preview=True)
        return create_app(
            dsn, issuer=issuer, resource_url=resource,
            publishable_key=os.getenv('WORKOUT_AGENT_PREVIEW_CLERK_PUBLISHABLE_KEY'),
            session_audience=audience,
            equipment_read_only=os.getenv('WORKOUT_EQUIPMENT_READ_ONLY') == 'yes',
            agent_enabled=enabled, agent_provider=preview_provider(os.environ),
            review_enabled=os.getenv('WORKOUT_ROUTINE_REVIEW_ENABLED') == 'yes',
            agent_public_lookup=public_message, agent_mode='live', agent_observer=preview_audit,
        )
    issuer = os.getenv('WORKOUT_OAUTH_ISSUER')
    resource = os.getenv('WORKOUT_MCP_RESOURCE_URL')
    if issuer and resource:
        return create_app(
            issuer=issuer, resource_url=resource, jwks_url=os.getenv('WORKOUT_OAUTH_JWKS_URL'),
            publishable_key=os.getenv('WORKOUT_CLERK_PUBLISHABLE_KEY'),
            session_audience=os.getenv('WORKOUT_CLERK_SESSION_AUDIENCE') or None,
            equipment_read_only=os.getenv('WORKOUT_EQUIPMENT_READ_ONLY') == 'yes',
            agent_enabled=enabled,
        )
    return _unconfigured_workout()


def _unconfigured_workout(*, preview=False):
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.api_route('/mcp', methods=['GET', 'POST', 'DELETE'])
    async def unavailable():
        return JSONResponse({'error': 'Workout OAuth is not configured'}, status_code=503)

    if preview:
        @api.get('/app')
        async def preview_unavailable():
            return JSONResponse({'error': '격리 Preview 운동 앱이 설정되지 않았습니다.'},
                                status_code=503, headers={'Cache-Control': 'no-store'})

        @api.post('/api/agent/chat')
        @api.post('/api/agent/confirm')
        async def agent_unavailable():
            return agent_error('agent_not_configured', 503)

    return api


app = from_environment()
