"""Serve the workout editor and its tools over Streamable HTTP."""

import os
import logging
from typing import Any

from mcp import types
from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .entry import ROOT, build_service
from .service import Blocked, Service

WIDGET_URI = 'ui://workout/v1.html'
WIDGET_MIME_TYPE = 'text/html;profile=mcp-app'
INSTRUCTIONS = (
    '운동 기록 앱. 기록 입력은 open_workout으로 화면을 연다. 사용자가 루틴 변경을 말로 요청하면 '
    'list_routines로 현재 루틴 전체와 기록된 종목 이름(known_exercises)을 확인하고, 바뀐 결과의 루틴 전체를 '
    'propose_routine_change로 제출해 lines와 warnings를 사용자에게 그대로 보여 준다. 사용자가 명시적으로 '
    '확인한 뒤에만 apply_routine_change를 호출한다. 같은 운동은 known_exercises의 이름을 글자 그대로 써야 '
    '지난 기록과 다음 목표가 이어진다. 기구를 추가할 때는 브랜드와 운동 이름이 있는 일반 종목 행을 보낸다. '
    '자동 연결 여부는 서버의 lines와 warnings를 확인한다. 되돌리기는 list_routines(version=N)의 restore_routines가 있으면 '
    '그 값을, 없으면 routines를 다시 제안한다.'
)


def _invoke(fn, *args) -> dict[str, Any]:
    try:
        return fn(*args)
    except Blocked as exc:
        return {'state': 'error', 'error': str(exc)}
    except Exception as exc:
        logging.getLogger(__name__).warning('Workout MCP tool failed (%s)', type(exc).__name__)
        return {'state': 'error', 'error': '요청을 처리하지 못했습니다. 입력을 확인하고 다시 시도하세요.'}


def create_server(
    service: Service, port: int = 8788, *,
    transport_security: TransportSecuritySettings | None = None,
    auth: AuthSettings | None = None, token_verifier: TokenVerifier | None = None,
) -> FastMCP:
    server = FastMCP(
        '운동 기록 앱',
        instructions=INSTRUCTIONS,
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

    @server.resource(WIDGET_URI, mime_type=WIDGET_MIME_TYPE,
                     meta={'ui': {'csp': {'connectDomains': [], 'resourceDomains': []}}})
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

    if hasattr(service, 'list_routines'):
        register_routine_tools(server, service)
    if hasattr(service, 'progress'):
        @server.tool(annotations=read_only)
        def get_progress(exercise: str | None = None, slot_id: str | None = None,
                         equipment_id: str | None = None) -> dict[str, Any]:
            """종목별 점진적 과부하 진행 상황을 조회합니다.

            기준: 같은 중량에서 목표 세트 총 반복수. 직전 중량에서 모든 세트가 범위 상단에 닿은 뒤
            새 중량에서 모든 세트가 하단 이상이면 '증량 달성'으로 따로 봅니다.
            exercise가 없으면 현재 루틴의 모든 종목 상태(status, latest, spark)를, 있으면 그 종목의
            날짜별 기록(sessions)까지 돌려줍니다. 상태 판정 기준값은 앱 기본값이며 근성장을 직접 측정하지 않습니다.
            기구별 상세는 exercise 대신 slot_id와 equipment_id를 함께 보내세요.
            해당 슬롯의 기존 미지정 기록은 equipment_id="unspecified"로 조회합니다.
            """
            if slot_id is None and equipment_id is None:
                return _invoke(service.progress, exercise)
            return _invoke(service.progress, exercise, slot_id, equipment_id)

    return server


def register_routine_tools(server: FastMCP, service) -> None:
    """Model-visible tools so ChatGPT can change routines from a conversation (preview, then apply)."""

    @server.tool(annotations=types.ToolAnnotations(readOnlyHint=True))
    def list_routines(version: int | None = None) -> dict[str, Any]:
        """로그인한 사용자의 운동 루틴 전체를 조회합니다.

        결과: version(현재 버전), routines(표시 순서대로 루틴 배열), known_exercises(지금까지 기록한 종목 이름),
        history(최근 버전 목록, version 0은 기본 루틴), limits(입력 제한).
        version을 주면 그 버전의 루틴을 돌려줍니다. 기구 추가 전 버전으로 되돌릴 때 restore_routines가
        있으면 그 값을 제안에 사용하세요. 루틴을 바꾸기 전에 반드시 먼저 호출하세요.
        """
        return _invoke(service.list_routines, version)

    @server.tool(annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False))
    def propose_routine_change(routines: list[dict[str, Any]], note: str = '') -> dict[str, Any]:
        """루틴 변경 미리보기를 만듭니다. 아직 아무것도 바뀌지 않습니다.

        routines에는 바뀐 일부가 아니라 변경 후의 루틴 전체를 표시 순서대로 넣으세요. 빠진 루틴은 삭제됩니다.
        각 루틴: {"id": "UPPER A", "label": "상체 A", "body": "가슴 + 등", "note": "",
        "exercises": [{"name": "벤치프레스", "sets": 3, "reps_min": 8, "reps_max": 12, "rest_seconds": 150}]}.
        sets 1~5, reps 1~100, rest_seconds 15~600, 휴식일은 exercises를 비웁니다.
        기구 추가는 예를 들어 '너틸러스 하이로우'를 일반 종목 행으로 넣고 기존 운동과 같은 목표를 보내세요.
        하이로우·랫풀다운과 라이프 피트니스·너틸러스는 서버가 기존 슬롯의 옵션으로 제안하며
        모호함이 있으면 확인할 내용을 반환합니다. 명시 편집에서는 slot_id와 legacy_name을 유지하세요.
        옵션을 모두 끄는 경우 equipment_options를 빈 목록으로 명시합니다.
        같은 운동은 list_routines의 known_exercises 이름을 글자 그대로 써야 지난 기록이 이어집니다.
        결과의 lines(변경 내용)와 warnings(기록 연결 경고)를 사용자에게 보여 주고 확인을 받으세요.
        """
        return _invoke(service.propose_routines, routines, note)

    @server.tool(annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True))
    def apply_routine_change(token: str) -> dict[str, Any]:
        """사용자가 확인한 루틴 변경 미리보기를 적용합니다.

        propose_routine_change의 token만 받습니다. 사용자가 변경 내용을 보고 명시적으로 동의한 경우에만 호출하세요.
        이전 버전은 보관되어 list_routines(version=N)로 되돌릴 수 있습니다. 운동 기록은 바뀌지 않습니다.
        """
        return _invoke(service.apply_routines, token)


def main() -> None:
    if os.getenv('WORKOUT_MODE') == 'drive' and os.getenv('WORKOUT_PRIVATE_GATEWAY') != 'yes':
        raise SystemExit('Drive mode requires authenticated private gateway before startup')
    server = create_server(build_service(), port=int(os.getenv('PORT', '8788')))
    server.run(transport='streamable-http')


if __name__ == '__main__':
    main()
