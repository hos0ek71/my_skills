"""Serve the workout editor and its tools over Streamable HTTP."""

import os
from typing import Any

from mcp import types
from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .entry import ROOT, build_service
from .service import Service

WIDGET_URI = 'ui://workout/v1.html'
WIDGET_MIME_TYPE = 'text/html;profile=mcp-app'


def _invoke(fn, *args) -> dict[str, Any]:
    try:
        return fn(*args)
    except Exception as exc:
        return {'state': 'error', 'error': str(exc)}


def create_server(
    service: Service, port: int = 8788, *,
    transport_security: TransportSecuritySettings | None = None,
    auth: AuthSettings | None = None, token_verifier: TokenVerifier | None = None,
) -> FastMCP:
    server = FastMCP(
        '운동 기록 앱',
        host='127.0.0.1',
        port=port,
        stateless_http=True,
        json_response=True,
        transport_security=transport_security,
        auth=auth,
        token_verifier=token_verifier,
    )
    app_only = {'ui': {'visibility': ['app']}}
    read_only = types.ToolAnnotations(readOnlyHint=True)
    draft_write = types.ToolAnnotations(readOnlyHint=False, destructiveHint=False)

    @server.resource(WIDGET_URI, mime_type=WIDGET_MIME_TYPE)
    def widget() -> str:
        return (ROOT / 'frontend' / 'widget.html').read_text(encoding='utf-8')

    # FastMCP uses the parameterized return type to emit structuredContent.
    @server.tool(meta={'ui': {'resourceUri': WIDGET_URI}}, annotations=read_only)
    def open_workout(routine: str | None = None) -> dict[str, Any]:
        """운동 기록 화면을 엽니다. 루틴 ID가 없으면 선택 화면을 표시합니다."""
        return _invoke(service.open, routine)

    @server.tool(meta=app_only, annotations=read_only)
    def get_routine(routine: str) -> dict[str, Any]:
        """루틴 구성과 종목별 최근 기록 및 목표를 조회합니다."""
        return _invoke(service.routine, routine)

    @server.tool(meta=app_only, annotations=read_only)
    def get_draft(id: str) -> dict[str, Any]:
        """운동 초안과 저장 버전을 조회합니다."""
        return _invoke(service.draft, id)

    @server.tool(meta=app_only, annotations=draft_write)
    def save_draft(id: str, revision: int, data: dict[str, Any]) -> dict[str, Any]:
        """수정한 운동 초안을 현재 버전과 대조해 임시 저장합니다."""
        return _invoke(service.save_draft, id, revision, data)

    @server.tool(meta=app_only, annotations=draft_write)
    def prepare_save(payload: dict[str, Any]) -> dict[str, Any]:
        """완료한 종목을 검증하고 저장 미리보기와 확인 토큰을 반환합니다."""
        return _invoke(service.prepare, payload)

    @server.tool(
        meta=app_only,
        annotations=types.ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True,
        ),
    )
    def commit_save(token: str) -> dict[str, Any]:
        """확인 토큰으로 운동 기록을 확정 저장합니다."""
        return _invoke(service.commit, token)

    return server


def main() -> None:
    if os.getenv('WORKOUT_MODE') == 'drive' and os.getenv('WORKOUT_PRIVATE_GATEWAY') != 'yes':
        raise SystemExit('Drive mode requires authenticated private gateway before startup')
    server = create_server(build_service(), port=int(os.getenv('PORT', '8788')))
    server.run(transport='streamable-http')


if __name__ == '__main__':
    main()
