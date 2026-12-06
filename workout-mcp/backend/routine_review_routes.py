"""Authenticated, local-only routine review endpoints."""
from time import monotonic
from typing import Annotated, Literal

from fastapi import Request
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .agent_engine import REQUEST_SECONDS
from .agent_routes import _respond, agent_error, authenticate, read_object
from .routine_review_service import ReviewError


RoutineId = Annotated[str, Field(min_length=1, max_length=30)]
CandidateId = Annotated[str, Field(min_length=1, max_length=64)]


class ReviewRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')


class Profile(ReviewRequest):
    goal: Literal['strength', 'hypertrophy', 'maintenance']
    priority: Literal['balanced', 'chest', 'shoulders', 'back', 'legs', 'arms', 'core']
    weekly_plan: list[RoutineId] = Field(default_factory=list, max_length=7)


class Analyze(ReviewRequest):
    routine: RoutineId
    profile: Profile


class Selection(ReviewRequest):
    analysis_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    selection_revision: int = Field(ge=0, le=2**31-1)


class Preview(Selection):
    selected_ids: list[CandidateId] = Field(max_length=64)


def add_review_routes(api, review, verifier, origin):
    async def call(request, schema, method):
        deadline = monotonic() + REQUEST_SECONDS
        user, failure = await authenticate(request, verifier, origin)
        if failure is not None:
            return failure
        body, failure = await read_object(request, 8192)
        if failure is not None:
            return failure
        try:
            parameters = schema.model_validate(body).model_dump()
        except ValidationError:
            return agent_error('invalid_review_request', 400)
        context = auth_context_var.set(AuthenticatedUser(user))
        try:
            result = await run_in_threadpool(method, **parameters, deadline=deadline)
            return _respond(result)
        except ReviewError as error:
            return agent_error(error.code, error.status)
        except TimeoutError:
            return agent_error('review_timeout', 504)
        finally:
            auth_context_var.reset(context)

    @api.post('/api/routine-review/analyze')
    async def analyze(request: Request):
        return await call(request, Analyze, review.analyze)

    @api.post('/api/routine-review/preview')
    async def preview(request: Request):
        return await call(request, Preview, review.preview)

    @api.post('/api/routine-review/cancel')
    async def cancel(request: Request):
        return await call(request, Selection, review.cancel)
