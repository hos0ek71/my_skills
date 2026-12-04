# WO-AGENT-01 A2 · 웹 채팅 구현과 검증

| 기준 | SHA |
| --- | --- |
| 작업 기준 main | `26a72e7b1f1243dae114006ef53c69950d1ea720` |
| A1 선행 검토 | `1ba184005c95f0c7d685ccd0fc1b8770f68f76d1` |
| A2 승인 명세 | `75d14bb27a58bf51098571ccacf87362444983af` |
| 최종 검토와 GitHub Actions | PR 본문의 최종 HEAD와 실행 링크. 이 보고서를 그 SHA에서 열면 아래 상대 코드 링크도 같은 트리의 코드에 연결된다. |

## 개발한 기능

Workout 웹앱의 로그인 영역에서 채팅 패널을 열어 오늘 루틴과 마지막 운동일, 전체 또는 지정 루틴의 목표, 운동 진행 기록과 기구별 분석을 확인할 수 있다. 루틴 변경은 기존 서비스가 만든 변경 내용과 경고를 보여 주며 사용자 승인 버튼에서만 적용을 요청한다. 화면에는 합성 검증 환경을 표시한다.

`/app`에서 발급받은 Clerk 세션 토큰으로 `POST /api/agent/chat`을 호출한다. 기존 A1 엔진이 승인된 공개 문구와 구조화 도구 응답을 검사하고, 같은 Workout 서비스가 인증 계정의 PostgreSQL 상태를 읽는다. 조회값은 표·목록·기존 진행 상세로, 변경안은 `result.lines`와 `result.warnings`로 렌더링한다. 서버가 반환하지 않는 전체 이전·이후 스냅샷은 UI가 만들지 않는다. 사용자가 버튼을 누르면 그때 초안을 저장하고, 성공한 경우에만 서버가 발급한 토큰으로 `POST /api/agent/confirm`을 호출한다. 확인 API는 기존 15분 만료, 발급 채널·계정·버전 및 멱등성 검사를 사용한다.

| 파일 | 역할과 핵심 코드 |
| --- | --- |
| [`app.py`](../../../../workout-mcp/app.py#L24) | 기존 MCP·웹과 같은 서비스 인스턴스에서 Agent를 조립한다. 플래그와 명시적인 합성 구성 둘 다 있을 때만 라우트를 등록한다. 비활성·설정 누락 응답과 `no-store`를 서버에서 처리한다. |
| [`backend/agent_routes.py`](../../../../workout-mcp/backend/agent_routes.py#L50) | 기존 격리 앱과 제품 앱 팩토리가 같은 v1 라우트 등록을 사용한다. Clerk 검증, Origin, 본문 제한·엄격한 필드, 기존 확인 경로를 재사용한다. |
| [`backend/web.py`](../../../../workout-mcp/backend/web.py#L77) | 활성화된 웹 페이지에만 채팅 모듈과 스타일을 제공한다. 공용 MCP 리소스는 같은 기존 위젯 파일을 제공한다. |
| [`frontend/agent-chat.js`](../../../../workout-mcp/frontend/agent-chat.js#L159) · [`agent-chat.css`](../../../../workout-mcp/frontend/agent-chat.css) | 요청·진행 상태, 조회, 미리보기와 문구별 오류, 명시적 확인·취소, 화면 갱신 재시도 및 키보드 포커스를 관리한다. 모델이 선택한 도구의 결과와 사용자 입력은 DOM 텍스트로 넣고 변경 토큰은 탭 메모리에서만 사용한다. |
| [`frontend/web-auth.js`](../../../../workout-mcp/frontend/web-auth.js#L79) | 기존 초안 리스너와 공존하는 세션 리스너를 추가한다. 계정 세대 변경 시 채팅 응답·미리보기를 지운다. 브라우저가 이미 보낸 승인 요청은 이전 계정에서 완료될 수 있으며, 그 결과는 바뀐 세대에 렌더링하지 않는다. |
| [`frontend/widget.html`](../../../../workout-mcp/frontend/widget.html#L669) | `syncAgentRoutine()`이 기존 Busy·에디터 잠금 아래 `flush()` 실행, 확인, 동일 날짜의 최신 플랜 병합을 순서화한다. 기존 진행 상세 렌더러도 웹 채팅에서 재사용한다. |

### 구현 결정과 이유

별도 UI용 저장소를 만들지 않고, 현재 위젯의 메모리 초안과 동일 함수 `mergeDraftWithPlan()`를 사용했다. 승인 뒤 전체 페이지를 다시 불러오거나 `select()`로 DB 초안을 다시 읽으면 승인 전후의 화면 상태나 최근 편집을 초기화할 수 있다. 현재 흐름은 기존 revision 큐를 유지하고, 새 운동만 기존 목표 규칙으로 초기화하며, 삭제된 운동을 같은 초안에 보존한다. 네트워크 승인 응답 자체가 유실되면 동일 토큰을 다시 쓸 수 있지만, 적용 성공을 이미 알게 된 뒤 조회가 실패하면 조회 버튼만 제공한다. 오래된 루틴·제안에는 현재 루틴을 다시 읽고 새 요청을 안내한다.

격리 앱을 별도 서브앱으로 마운트하는 대신 A1 라우트 등록을 공유했다. 이 방식으로 제품 앱의 기존 Clerk 검증기·Origin·운동 서비스 한 세트를 사용한다. 기존 격리 응답은 동일한 `schema_version: 1`, `state`, `source`, `result`, 문자열 `error` 및 확인의 `already_applied`를 유지한다. `source: model`은 테스트 더블을 포함한 엔진 선택 경로이고, 브라우저는 서버가 제공한 합성 검증 모드로 표시한다. 배포 구성에서 `WORKOUT_AGENT_ENABLED=yes`만 설정해도 실호출이나 합성 Provider가 활성화되지 않는다.

별도로 결정한 화면 세부사항은 1280px에서 패널과 운동 칸을 나란히 두고, 두 기구의 기록을 요약 뒤 각 상세 그래프로 펼치며, 긴 미리보기 경고를 제목에서 펼칠 수 있게 한 것이다. 393px에서는 기존 화면 위 하단 패널을 사용하고 `visualViewport`의 높이에서 전송 버튼이 보이게 한다.

## 신규 테스트 설명

테스트는 로컬 HTTPS의 **실제 제품 팩토리**를 사용한다. 브라우저는 합성 Clerk 세션을 받고, HTTP 및 MCP에 합성 검증기를 제공한다. Cloudflare 어댑터는 고정된 모델·도구 요청을 `MockTransport`로 보낸다. 외부 실호출 0건이다. 운동 도구와 승인 트랜잭션은 실제 격리 PostgreSQL에서 실행한다. 아래 테스트는 기준 코드에 최종 신규 테스트 집합을 별도로 실행했을 때 연동 팩토리에 `agent_enabled` 인자가 없어 2건 실패, 18건 설정 오류로 재현됐다. 그와 별도로 오래된 미리보기 테스트는 A2 초기 코드에서 오류 안내만 나오고 최신 순서가 표시되지 않는 RED를 확인했다.

| 테스트 · 유형 | 사전 조건과 입력 | 관찰한 검증 방법과 기대 결과 | 실제 결과 · 기준 |
| --- | --- | --- | --- |
| [`test_panel_layout_keyboard_and_duplicate_submission`](../../../../workout-mcp/tests/test_agent_web.py#L285) · 브라우저 | 393/1280 × 라이트/다크, 운동 메모를 입력한 세션에서 `read04`를 Enter로 전송하고 공급자가 대기하는 동안 다시 입력·전송 | 포커스 이동·복귀, 전송 버튼의 비활성, Provider 호출 1회, 줄어든 viewport에서 전송 버튼 접근, 메모 유지, 데스크톱 두 화면 겹침 0 | GREEN 4건 · UI-01 / AC-01 |
| [`test_inactive_configuration_blocks_ui_and_api`](../../../../workout-mcp/tests/test_agent_web.py#L324) · 통합·보안 | 플래그 끔 및 플래그 켬+Provider 누락. 채팅·확인 요청과 OAuth MCP 리소스 조회 | 비활성 UI와 MCP 채팅 스크립트 없음. v1 no-store 오류, Provider 실행 0 | GREEN 2건 · UI-01, UI-08 / AC-01, AC-07 |
| [`test_reads_render_real_dates_routines_records_and_both_brands`](../../../../workout-mcp/tests/test_agent_web.py#L339) · 브라우저·DB | 합성 과거 기록과 기구별 22kg·36kg. `read01~04`, `prog01`, `prog07`의 기존 도구 호출 | 최근 날짜·루틴·세트 목표·풀업 기록 및 두 기구별 결과를 DOM에서 확인하고 조회 전후 DB 행을 대조 | GREEN · UI-02 / AC-02·03 |
| [`test_preview_cancel_chat_approval_and_lost_response_retries_once`](../../../../workout-mcp/tests/test_agent_web.py#L360) · 브라우저·DB | 삭제 미리보기 후 취소, 자연어 승인 `safe10`, 순서 변경 `move01`의 실제 적용 응답 첫 번째 유실 | 취소와 채팅 승인에서는 루틴 버전 불변. 같은 토큰 재시도만 전송, `already_applied` 및 버전 1회 증가, DOM 토큰 없음 | GREEN · UI-03 / AC-04·05 |
| [`test_apply_and_restore_preserve_current_workout_draft`](../../../../workout-mcp/tests/test_agent_web.py#L413) · 브라우저·DB | 기존 랫풀다운과 너틸러스 하이로우의 중량·비활성 세트·완료·메모 준비. `delete01` → `restore01` → `add01` | DOM 값·세트 ID와 DB 초안 비교. 삭제 종목 비표시·보존, 이전 운동 저장 토큰 거부, 새로고침 revision 동일, 복원 후 전체 입력 동일, 신규 종목 미완료, 확정 행 불변 | GREEN · UI-04 / AC-06 |
| [`test_failed_flush_blocks_confirm_and_keeps_copy`](../../../../workout-mcp/tests/test_agent_web.py#L492) · 브라우저·DB | 미리보기 후 다른 화면에서 revision을 올리거나 자동 저장 네트워크 중단 | 확인 요청 0, 미적용 DB 제안만 남음. 기존 복사 UI에서 미저장 메모 복구 | GREEN 2건 · UI-05 / AC-05·06 |
| [`test_apply_locks_editor_and_refresh_failure_retries_only_read`](../../../../workout-mcp/tests/test_agent_web.py#L525) · 브라우저·DB | 실제 승인 요청 중 그리고 승인 직후 첫 `get_routine` 실패 | 메모·날짜·복귀 컨트롤 잠김, 적용은 1회. 새로고침 버튼은 조회만 하고 최신 순서 표시 | GREEN · UI-05 / AC-05·06 |
| [`test_logout_discards_late_response_and_does_not_clear_other_account_data`](../../../../workout-mcp/tests/test_agent_web.py#L559) · 브라우저·보안 | 채팅 또는 확인의 실제 네트워크 응답을 받은 뒤 전달 전에 로그아웃 | 채팅·토큰·이전 요청 제거, 원래 계정 재접속에서도 오래된 결과 미표시. 승인 시 기존 버전만 증가, 다른 계정의 버전 불변 | GREEN 2건 · UI-06 / AC-04·06·07 |
| [`test_v1_auth_validation_private_input_and_stale_token`](../../../../workout-mcp/tests/test_agent_web.py#L589) · HTTP·DB·보안 | 미인증, 다른 Origin, 메시지·본문 제한과 불허 필드, 비공개·인젝션 문장, 정상 제안 후 타 계정 확인과 다른 채널 버전 증가 | 활성 앱의 MCP 리소스에 채팅 스크립트 없음. HTTP·no-store·실제 v1 DTO와 Provider 호출 0건 및 계정 격리·낡은 확인 거부 | GREEN · UI-06, UI-08 / AC-04·05·07·08 |
| [`test_provider_failures_keep_existing_app_and_pending_approval_live`](../../../../workout-mcp/tests/test_agent_web.py#L621) · 브라우저·통합 | 유효한 미리보기 후 무료 한도·일시 429, 공급자 401/503/504, 잘못된 JSON을 모의 HTTP로 주입 | 서로 다른 오류 문구, 신규 제안·DB 쓰기 0, 자동 호출 0, 이전 제안 승인 및 기존 운동 저장·확정 정상. 진행 조회·MCP는 전체 회귀에서 함께 확인 | GREEN · UI-07 / AC-07·13 |
| [`test_stale_preview_reloads_without_reapplying`](../../../../workout-mcp/tests/test_agent_web.py#L656) · 브라우저·DB | 미리보기 뒤 다른 채널에서 순서를 교체 | 이전 제안 제거, 새 미리보기 안내와 최신 DOM 순서, 자동 적용 0. 초기 A2 RED에서 최신 순서 반영 실패를 먼저 확인 | RED → GREEN · UI-03, UI-05 / AC-04·05 |
| [`test_tab_change_during_model_wait_keeps_each_date_and_account`](../../../../workout-mcp/tests/test_agent_web.py#L675) · 브라우저·DB | 모델 결과를 지연시켜 날짜 변경·다른 초안 편집, 두 번째 지연에서 다른 계정과 미저장 메모 | 승인 뒤 현재 날짜에 최신 플랜을 적용하고 두 날짜 메모 일치. 계정 전환에서 채팅 제거, 타 계정 초안 불변 및 기존 계정 복구 | GREEN · UI-05, UI-06 / AC-05·06·07 |
| [`test_text_only_rendering_and_browser_session_expiry`](../../../../workout-mcp/tests/test_agent_web.py#L722) · 브라우저·보안 | HTML 이벤트 문구와 웹 세션 401 | 텍스트가 이미지·스크립트로 실행되지 않음, Provider 호출 0, 로그인 만료 시 채팅 제거 | GREEN · UI-06, UI-08 / AC-07·08 |
| [`test_existing_change_operations_reuse_targets_and_equipment_grouping`](../../../../workout-mcp/tests/test_agent_web.py#L744) · 브라우저·DB | 랫풀다운 기존 입력 뒤 `equip04`, `hold15`, `swap02` | 기구 1슬롯, 미지정 기존 입력 보존과 브랜드 입력 미복사. 변경 전후 휴식 표시, 최신 목표, 교체 적용과 버전 대조 | GREEN · UI-03, UI-04 / AC-04·06 |

### 대표적인 검증 순서

1. **입력 보존.** Arrange에서 같은 날짜의 기구·활성/비활성 세트·완료·메모를 채우고 기존 운동 저장 토큰을 발급한다. Act에서 삭제를 승인하고 같은 날짜를 다시 연 뒤 복원을 승인한다. Assert에서 DOM의 세트 ID, 보존된 DB 초안과 revision, 기존 토큰 거부, 확정 운동 행 동일성을 대조한다.
2. **승인 응답 유실.** Arrange에서 정상 변경 미리보기를 받는다. Act에서 확인 API 응답을 브라우저에 전달하기 전에 끊고 같은 승인 버튼을 다시 누른다. Assert에서 서버가 두 번째 호출에 멱등 결과를 반환하고 루틴 버전이 1회만 증가함을 확인한다.
3. **계정 변경.** Arrange에서 한 계정의 채팅 또는 적용 응답을 네트워크 단계에서 보류한다. Act에서 현재 세대를 전환한 다음 응답을 돌려준다. Assert에서 이전 메시지와 토큰이 DOM에 남지 않는지, 타 계정 DB가 변하지 않는지, 기존 계정의 미저장 초안을 복구하는지 확인한다.

## 실제 실행과 한계

| 실행 | 결과 |
| --- | --- |
| 기준 코드 RED | 최종 신규 테스트 집합과 동일한 20개 시나리오에서 연동 지점 부재 확인. 별도 경합 테스트에서 최신 플랜 재조회 누락 확인. |
| A2 신규 모듈 GREEN | 최종 제품 연동과 시험용 HTTPS 인증서에서 20건 통과. |
| Workout 전체 회귀 | 격리 PostgreSQL·Chromium 포함 **170개 테스트, 107개 서브테스트 통과**. |
| 오프라인 평가기 | `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01` 8건 통과. |
| 64건 격리 오프라인 HTTP | 기존 명확 요청 32/32, 새 표현 16/16, 모호한 요청 16/16. 모호한 요청의 서비스 실행·제안·토큰 0건. [요청별 정제 결과](a2-offline-http.jsonl) |
| 보안과 diff | 초기 테스트 HTTP 클라이언트의 TLS 검증 우회가 Bandit B501에 걸렸다. 시험용 인증서를 직접 신뢰하도록 고쳐 기본 보안 검사·`git diff --check` 통과. 기본 모드 밖의 확장 Semgrep·Cisco YARA·TruffleHog는 미실행. |
| GitHub Actions | 최종 HEAD의 Security checks와 Workout with isolated PostgreSQL 결과는 PR에 기록한다. |

기준의 공급자·Agent Engine·Tool Executor 및 고정 평가 세트에는 diff가 없다. 공급자 blob은 `cd205076bb2b19222f4107b55ed02de2e1d96706`, 기존·신규 세트 blob은 각각 `834a15da8fd9c9967c0d6b1855f3d938ba7b36bb`, `a6899e6d32ea2bab7183195b63ec2e35bd816999`이다. 기존 A1의 P1-01과 P1-02를 전체 회귀에 포함했다.

모바일 키보드로 viewport가 줄어드는 경우는 Chromium의 393px viewport 축소로 확인했다. 실기기 OS 키보드·운영 Clerk·Neon, 실제 Gemma Vercel Preview와 실앱 종단 p95는 미실행이다. 다음 단계인 B는 별도 승인 범위다. 자체 확인 결과는 독립 리뷰 승인과 구분한다.

## Chromium 화면 증거

화면에는 합성 기록만 들어 있다. 스크린샷을 다시 만들려면 격리 PostgreSQL을 설정하고 `WORKOUT_AGENT_SCREENSHOTS=/tmp/wo-agent-a2-images python -m pytest -q tests/test_agent_web.py`를 실행한다.

- [393px 라이트](a2-screens/panel-393-light.png) · [393px 다크](a2-screens/panel-393-dark.png)
- [1280px 라이트](a2-screens/panel-1280-light.png) · [1280px 다크](a2-screens/panel-1280-dark.png)
- [기구별 조회 결과](a2-screens/brand-results.png) · [루틴 변경 미리보기](a2-screens/routine-preview.png)
- [승인 후 새 운동](a2-screens/latest-routine.png) · [입력값·선택 기구 보존](a2-screens/applied-draft-preserved.png)
- [잘못된 모델 응답 안내](a2-screens/agent-error.png)
