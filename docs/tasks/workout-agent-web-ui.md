# WO-AGENT-01 A2 · 웹 채팅과 합성 MVP 통합

## 대상과 명세 확정

| 항목 | 값 |
|---|---|
| 작업 ID | WO-AGENT-01 A2 |
| 기준 커밋 및 대상 | `26a72e7b1f1243dae114006ef53c69950d1ea720` (`origin/main`, PR #11 병합 커밋) |
| 병합 전 A1 HEAD | `1ba184005c95f0c7d685ccd0fc1b8770f68f76d1` |
| 브랜치 | `dev/workout-agent-web-ui`, 별도 worktree |
| 승인 근거 | 사용자가 요청한 A2 합성 브라우저 통합, 테스트, 증거, 신규 PR과 CI 범위. 실제 Gemma 재호출과 Preview·운영 활성화는 별도 승인이 필요하다. |
| 승인된 명세 확정 SHA | 이 파일을 먼저 커밋하고 SHA를 PR에 기록한다. |

## 목표와 현재 문제

A1은 별도 FastAPI 앱에서 구조화 호출 및 승인 서비스를 검증했고 제품 `/app`에는 채팅이 없다. 실제 제품 앱 팩토리에 동일한 라우트와 동일한 `NeonWorkoutService` 인스턴스를 연결하고 격리 PostgreSQL과 합성 Provider로 브라우저까지 검증한다.

기준 SHA에서 공통 `AGENTS.md`, `REQUIREMENTS.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `REVIEW_POLICY.md`, `tasks/TEMPLATE.md`를 확인했다. 대상 경로에 적용되는 별도 하위 AGENTS·SKILL 파일은 없다. [Workout README](../../workout-mcp/README.md), [원래 명세](workout-gemini-agent.md), [A1 명세](workout-gemini-agent-isolated-backend.md), [초안 동기화](workout-draft-routine-sync.md), [기구 변형](workout-equipment-variants.md), [마지막 운동일](workout-routine-last-session.md), [운영 소스 복원](workout-production-source-recovery.md), [A1 증거](evidence/wo-agent-01/ISOLATED-BACKEND.md), [P1-01](evidence/wo-agent-01/P1-01.md), [P1-02](evidence/wo-agent-01/P1-02.md)를 대조했다. 소스는 `app.py`, `backend/{web,agent_routes,agent_provider,agent_engine,agent_tools,neon_service,postgres_store}.py`, `frontend/{widget.html,web-auth.js}`, 관련 UI·웹·Agent·MCP·PostgreSQL 테스트가 기준이다.

## 범위와 영향

- [INV-01~06, WO-01~03, SE-01](../REQUIREMENTS.md) 및 [DEC-04·06](../DECISIONS.md)를 유지한다. 기존 Agent Engine, Provider, Tool Executor, 루틴 서비스, DB 및 MCP·`/api/tool`을 재사용한다. 제품 호출은 기본 꺼짐이며 서버에서도 실행을 막는다. `WORKOUT_AGENT_ENABLED=yes` 외에도 명시적인 서버 측 합성 Provider 및 공개 문구 구성이 필요하다. 환경변수만으로 A2 합성 Provider나 실호출을 활성화할 수 없다.
- 기존 격리 팩토리와 웹이 같은 라우트 등록 함수를 사용한다. 현재 v1의 `schema_version: 1`, `state` 및 `source`, `result`, 평면 문자열 `error`를 보존한다. 조회는 서비스 결과이고 비교는 배열이다. 미리보기는 `result.token/base_version/lines/warnings`를 사용한다. 전체 이전·이후 스냅샷이나 후보의 `answer`는 현재 반환되지 않으므로 기존 `lines`의 변경 전후 정보만 렌더링한다. 확인은 최상위 `version`과 `already_applied`를 쓴다. 기존 DTO의 `source: model`은 엔진의 선택 경로를 표현하므로 수정하지 않고, A2에서는 서버가 합성 실행 환경임을 UI에 표시한다. 비활성 및 구성 누락은 동일한 오류 DTO로 표시한다.
- 웹 전용 스크립트·스타일·마크업을 작은 패널로 넣는다. 좁은 폭에서는 키보드가 줄인 viewport에 맞춘 하단 패널, 넓은 폭에서는 우측 패널을 사용한다. 기존 색·텍스트·폼과 DOM 텍스트 렌더링을 사용하고, 텍스트 입력·출력과 토큰을 탭 메모리에만 둔다.
- 채팅 전용 세션 리스너는 기존 초안 보호 리스너와 함께 동작한다. 요청과 토큰 획득 전후, JSON 파싱 뒤에 동일 세대인지 확인한다. 계정이 바뀌면 채팅·제안·요청 상태를 지운다. 진행 중인 루틴 확인은 기존 에디터의 Busy 경계를 저장 전부터 최신 플랜 병합까지 점유한다. 기존 `flush()`가 실패하면 네트워크 승인 호출을 막고 복사·복구 경로를 보존한다.
- 적용 후에는 현재 계정과 에디터 범위가 같을 때 기존 `get_routine`과 메모리의 같은 날짜 초안을 병합한다. 최신 초안으로 재초기화하여 값을 덮어쓰는 대신 기존 revision·충돌·자동 저장 경로를 사용한다. 미리보기는 적용 결과가 확인되면 폐기하고, 화면 갱신이 실패하면 같은 토큰으로 다시 적용하는 대신 조회만 다시 시도한다. 네트워크 응답 유실로 저장 성공을 아직 모르는 경우에는 동일 토큰을 명시적으로 재시도할 수 있다. 목록과 진행 상황에서는 기존 선택지 조회 경로를 사용한다.
- B의 실모델·Vercel Preview, 운영 배포·DB, 스키마 변경, 유료 사용, 자유 입력·실데이터 외부 전송, 지속 대화, 독립 라우팅, 기타 BACKLOG, main 병합은 제외한다.

## 완료 기준

| ID | 관찰 가능한 완료 조건 | 검증 |
|---|---|---|
| UI-01 / AC-01 | 웹에서만 키보드로 열기·닫기·보내기, 중복 방지, 꺼진 기능의 서버 차단 | Chromium 393/1280, 라이트·다크, 비활성 및 MCP 리소스 |
| UI-02 / AC-02·03 | 현재 계정의 오늘·마지막 날짜·전체·특정 루틴 및 운동·브랜드 분석 | 합성 Provider의 실제 기존 서비스·PostgreSQL 결과와 DOM, 조회 전후 행 대조 |
| UI-03 / AC-04·05 | 미리보기, 취소, 자연어 승인 차단, 별도 확인과 멱등 재시도 | 버전·계정·토큰·서비스 호출 및 브라우저 확인 |
| UI-04 / AC-06 | 신규·삭제·복원·목표·순서와 기존 초안·확정 운동 보호 | 날짜, 세트 ID, 기구·값·완료·비활성·메모, 보존 영역, revision 및 기존 토큰 비교 |
| UI-05 / AC-05·06 | 초안 저장 실패·충돌 또는 승인 중 화면 전환 보호 | 지연 주입, 확인 호출 수와 복구, 적용과 갱신 실패를 분리 |
| UI-06 / AC-04·06·07 | 계정과 세션 격리 | 두 합성 계정, 늦은 조회/확인, 교차 토큰·만료/로그아웃, 기존 복구 |
| UI-07 / AC-07·13 | 모델 오류에도 앱과 유효 제안 확인 정상 | 429, 공급자 401/503, 기한·잘못된 응답, 조회·저장·과부하 및 MCP |
| UI-08 / AC-02·07·08 | 고정 공개 문구·A1 계약과 방어 회귀 | P1-01/P1-02, 프라이버시·헤더, DTO 및 고정 64건 |
| UI-09 / AC-08·13 | 전체 테스트와 보안 결과, 한국어 보고서와 스크린샷 | 로컬 및 현재 HEAD의 필수 CI |

## 필수 테스트

| 검증 | 실행 |
|---|---|
| RED → GREEN | 기능 구현 전에 격리 FastAPI·Chromium과 DB를 사용한 신규 테스트 |
| 회귀 | `workout-mcp`에서 `python -m pytest -q tests`, 격리 PostgreSQL과 Playwright Chromium |
| A1 회귀 | 저장소 루트에서 `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01`, 기존 격리 HTTP 스크립트의 64건 오프라인 평가 |
| 보안·제출 | `./scripts/security-check.sh`, `git diff --check`, 기준 파일 blob 대조 및 최종 PR CI |
| 화면 | 393px·1280px 라이트·다크, 조회·미리보기·적용·입력 보존·오류의 합성 스크린샷 |

## 승인 후 변경 기록

요청의 범위와 기존 A1 외부 DTO를 유지한다. 새 외부 계약이나 승인 범위 변경이 필요한 경우 별도 확인을 받는다. A2 결과는 합성 환경의 통합 증거이며 B 단계의 실모델 품질과 운영 증거로 집계하지 않는다.
