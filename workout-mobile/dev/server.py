"""Local-only Workout fixture. Run from workout-mobile with python -m dev.server."""
import argparse
import asyncio
import inspect
import os
import re
import sys
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from time import monotonic

import psycopg
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware

# Share the actual domain implementation; keep this adapter outside the product app.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'workout-mcp'))
from backend.agent_engine import AgentEngine, MAX_MESSAGE, REQUEST_SECONDS
from backend.agent_routes import ERROR_STATUS, agent_error, read_object
from backend.agent_tools import ToolExecutor
from backend.neon_service import NeonWorkoutService
from backend.postgres_store import PostgresWorkoutStore
from backend.routine_review_routes import Analyze, Preview, ReviewRequest, Selection
from backend.routine_review_service import ReviewError, RoutineReviewService
from backend.web import MAX_BODY
from backend.workbook import Blocked

from .cluster import disposable_postgres
from .fixtures import FixturePlanner, seed


class Message(ReviewRequest):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)


class Confirmation(ReviewRequest):
    proposal_token: str = Field(pattern=r'^[a-f0-9]{32}$')


@contextmanager
def synthetic_actor():
    # Fixed fixture for the existing account-scoped functions. Never issued to a client.
    scope = AccessToken(token='synthetic', client_id='fixture', scopes=[], subject='workout-mobile',
                        claims={'iss': 'https://synthetic.invalid'})
    previous = auth_context_var.set(AuthenticatedUser(scope))
    try:
        yield
    finally:
        auth_context_var.reset(previous)


LOCAL_ORIGIN = r'http://(?:127\.0\.0\.1|localhost)(?::[0-9]+)?'


def make_app(*, review=False, chat=False):
    @asynccontextmanager
    async def lifespan(api):
        with disposable_postgres() as dsn:
            service = NeonWorkoutService(PostgresWorkoutStore(dsn))
            service.store.initialize()
            with synthetic_actor():
                seed(service)
            api.state.service = service
            if review:
                api.state.review = RoutineReviewService(service)
                api.state.review.initialize()
            if chat:
                planner = FixturePlanner()
                api.state.engine = AgentEngine(planner, ToolExecutor(service), planner.plans)
            yield

    api = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    api.add_middleware(CORSMiddleware, allow_origin_regex=LOCAL_ORIGIN,
                       allow_methods=['GET', 'POST'], allow_headers=['Content-Type'])
    # A single disposable user can edit from multiple emulator windows. Serialize calls so the
    # ordinary MCP proposal and its additional client-version precondition share one state.
    lock = asyncio.Lock()

    @api.middleware('http')
    async def local_fixture(request: Request, call_next):
        origin = request.headers.get('origin')
        if (not request.client or request.client.host not in ('127.0.0.1', '::1')
                or request.url.hostname not in ('localhost', '127.0.0.1', '10.0.2.2')
                or (origin and not re.fullmatch(LOCAL_ORIGIN, origin))):
            return JSONResponse({'error': 'local_development_only'}, status_code=403)
        with synthetic_actor():
            async with lock:
                result = await call_next(request)
        result.headers['Cache-Control'] = 'no-store'
        return result

    @api.get('/dev/status')
    def status():
        return {'synthetic': True, 'review': review, 'chat': 'synthetic' if chat else 'disabled'}

    @api.exception_handler(psycopg.Error)
    async def store_unavailable(request, error):
        return agent_error('workout_unavailable', 503)

    @api.exception_handler(ReviewError)
    async def review_error(request, error):
        return agent_error(error.code, error.status)

    @api.exception_handler(TimeoutError)
    async def timeout(request, error):
        return agent_error('review_timeout', 504)

    @api.post('/api/tool')
    async def tool(request: Request):
        command, failure = await read_object(request, MAX_BODY)
        if failure is not None:
            return failure
        service = api.state.service

        def propose(routines, note='', expected_version=None):
            if expected_version is not None and (type(expected_version) is not int
                    or expected_version != service.store.current_routines()[0]):
                raise Blocked('미리보기 이후 루틴이 바뀌었습니다. 최신 루틴을 다시 조회하세요.')
            return service.propose_routines(routines, note)

        methods = {'open_workout': service.open, 'get_routine': service.routine,
                   'get_draft': service.draft, 'save_draft': service.save_draft,
                   'prepare_save': service.prepare, 'commit_save': service.commit,
                   'get_progress': service.progress, 'list_routines': service.list_routines,
                   'propose_routine_change': propose, 'apply_routine_change': service.apply_routines}
        try:
            method = methods[command['name']]
            args = command.get('arguments', {})
            inspect.signature(method).bind(**args)
        except (KeyError, TypeError):
            return agent_error('invalid_tool_arguments', 400)
        try:
            result = await run_in_threadpool(method, **args)
        except Blocked as exc:
            result = {'state': 'error', 'error': str(exc)}
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            return agent_error('invalid_tool_arguments', 400)
        return {'structuredContent': result}

    async def validated(request, schema, limit, invalid):
        body, failure = await read_object(request, limit)
        if failure is not None:
            return None, failure
        try:
            return schema.model_validate(body), None
        except ValidationError:
            return None, agent_error(invalid, 400)

    if review:
        async def review_call(request, schema, method):
            deadline = monotonic() + REQUEST_SECONDS
            body, failure = await validated(request, schema, 8192, 'invalid_review_request')
            if failure is not None:
                return failure
            result = await run_in_threadpool(method, **body.model_dump(), deadline=deadline)
            return {'schema_version': 1, **result}

        @api.post('/api/routine-review/analyze')
        async def analyze(request: Request):
            return await review_call(request, Analyze, api.state.review.analyze)

        @api.post('/api/routine-review/preview')
        async def preview(request: Request):
            return await review_call(request, Preview, api.state.review.preview)

        @api.post('/api/routine-review/cancel')
        async def cancel(request: Request):
            return await review_call(request, Selection, api.state.review.cancel)

    if chat:
        @api.post('/api/agent/chat')
        async def completion(request: Request):
            deadline = monotonic() + REQUEST_SECONDS
            body, failure = await validated(request, Message, 8192, 'invalid_agent_request')
            if failure is not None:
                return failure
            result = await api.state.engine.chat(body.message, deadline=deadline)
            return JSONResponse({'schema_version': 1, 'mode': 'synthetic', **result},
                                status_code=ERROR_STATUS.get(result.get('error'), 200))

    if review or chat:
        @api.post('/api/agent/confirm')
        async def confirm(request: Request):
            body, failure = await validated(request, Confirmation, 512, 'invalid_agent_request')
            if failure is not None:
                return failure
            sources = {key for key, enabled in [('chat', chat), ('review', review)] if enabled}
            try:
                applied = await run_in_threadpool(api.state.service.confirm_agent_proposal, body.proposal_token,
                                                  active_sources=sources)
            except Blocked as error:
                if str(error).startswith(('루틴 변경 제안이 만료', '미리보기 이후 루틴이 바뀌었습니다')):
                    return agent_error('stale_proposal', 409)
                return agent_error('proposal_unavailable', 404)
            return {'schema_version': 1, 'state': 'applied', 'source': 'server', 'version': applied['version'],
                    'already_applied': applied.get('already_applied', False)}

    return api


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--review', action='store_true', help='enable local Python routine review')
    parser.add_argument('--chat', action='store_true', help='enable the synthetic chat planner')
    args = parser.parse_args()
    # This dedicated CLI owns its process. Other project runtimes retain their environment.
    for name in list(os.environ):
        if name.startswith('PG'):
            del os.environ[name]
    uvicorn.run(make_app(review=args.review, chat=args.chat), host='127.0.0.1', port=args.port,
                proxy_headers=False)


if __name__ == '__main__':
    main()
