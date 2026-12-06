"""Authenticated v1 agent routes, shared by the isolated and Workout apps."""

import re
from time import monotonic

from fastapi import FastAPI, Request
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from .agent_engine import MAX_MESSAGE, REQUEST_SECONDS
from .agent_provider import strict_json
from .web import MAX_TOKEN
from .workbook import Blocked


ERROR_STATUS = {
    'invalid_model_output': 502, 'agent_unavailable': 503, 'workout_unavailable': 503,
    'agent_timeout': 504, 'agent_quota_exhausted': 429, 'agent_rate_limited': 429,
    'stale_routine': 409,
}


def _respond(result, status=200):
    return JSONResponse({'schema_version': 1, **result}, status_code=status, headers={'Cache-Control': 'no-store'})


def agent_error(code, status):
    return _respond({'state': 'error', 'source': 'server', 'error': code}, status)


async def read_object(request, limit):
    if request.headers.get('content-type', '').split(';', 1)[0].lower() != 'application/json':
        return None, agent_error('invalid_media_type', 415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            return None, agent_error('agent_request_too_large', 413)
        body.extend(chunk)
    try:
        parsed = strict_json(body)
        if type(parsed) is dict:
            return parsed, None
    except (ValueError, RecursionError):
        pass
    return None, agent_error('invalid_agent_request', 400)


async def _read_one(request, limit, field):
    parsed, failure = await read_object(request, limit)
    if failure is not None:
        return None, failure
    if parsed.keys() != {field} or type(parsed[field]) is not str:
        return None, agent_error('invalid_agent_request', 400)
    return parsed[field], None


async def authenticate(request, verifier, origin):
    if request.headers.get('origin') not in (None, origin):
        return None, agent_error('invalid_origin', 403)
    header = request.headers.get('authorization', '')
    user = None
    if len(header) <= MAX_TOKEN + 7 and header.lower().startswith('bearer '):
        user = await run_in_threadpool(verifier.verify, header[7:])
    if user is None:
        return None, agent_error('login_required', 401)
    return user, None

def add_agent_routes(api, engine, service, verifier, origin, *, observer=None):
    @api.post('/api/agent/chat')
    async def chat(request: Request):
        started = monotonic()
        user, failure = await authenticate(request, verifier, origin)
        if failure is not None:
            return failure
        auth_ms = round((monotonic() - started) * 1000)
        message, failure = await _read_one(request, 8192, 'message')
        if failure is not None:
            return failure
        if not 0 < len(message) <= MAX_MESSAGE:
            return agent_error('invalid_agent_request', 400)
        context = auth_context_var.set(AuthenticatedUser(user))
        audit = {'auth_ms': auth_ms} if observer is not None else {}
        try:
            result = await engine.chat(message, deadline=started + REQUEST_SECONDS, audit=audit)
            status = ERROR_STATUS.get(result.get('error'), 200)
            if observer is not None:
                observer({**audit, 'state': result['state'], 'error': result.get('error'),
                          'server_ms': round((monotonic() - started) * 1000),
                          'proposal_token_issued': result['state'] == 'awaiting_approval'})
            return _respond(result, status)
        finally:
            auth_context_var.reset(context)


def add_confirm_route(api, service, verifier, origin, *, chat_enabled):
    @api.post('/api/agent/confirm')
    async def confirm(request: Request):
        user, failure = await authenticate(request, verifier, origin)
        if failure is not None:
            return failure
        value, failure = await _read_one(request, 512, 'proposal_token')
        if failure is not None:
            return failure
        if not re.fullmatch(r'[a-f0-9]{32}', value):
            return agent_error('invalid_agent_request', 400)
        context = auth_context_var.set(AuthenticatedUser(user))
        try:
            sources = set()
            if chat_enabled:
                sources.add('chat')
            if getattr(api.state, 'review_available', False):
                sources.add('review')
            result = await run_in_threadpool(service.confirm_agent_proposal, value, active_sources=sources)
            return _respond({'state': 'applied', 'source': 'server',
                             'version': result['version'], 'already_applied': result.get('already_applied', False)})
        except Blocked as error:
            if str(error).startswith(('루틴 변경 제안이 만료', '미리보기 이후 루틴이 바뀌었습니다')):
                return agent_error('stale_proposal', 409)
            return agent_error('proposal_unavailable', 404)
        finally:
            auth_context_var.reset(context)



def create_isolated_agent_app(engine, service, verifier, origin, *, observer=None):
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    add_agent_routes(api, engine, service, verifier, origin, observer=observer)
    add_confirm_route(api, service, verifier, origin, chat_enabled=True)
    return api
