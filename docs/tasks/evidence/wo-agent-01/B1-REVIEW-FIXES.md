# WO-AGENT-01 B1 · PR #15 리뷰 수정 검증

| 항목 | 검증 기준 |
| --- | --- |
| 기준 main | `6a6fc9941e4818c79c839f84356e37179d12851c` |
| 승인된 B 명세 | `52568ea0bd22a7564e62f67c0e04317ef797a3c1` |
| 수정 전 검토 HEAD | `9d3bbc0b918a87ef6838fff1c3d49ac446de25dc` |
| 범위 | B-01 Preview 구성 실패 격리, B-04 목표 인자 검증, B-07 기존 계약 회귀 |

## 변경 원리

- [`app.py`의 `from_environment()`](../../../../workout-mcp/app.py#L115)와 [`agent_preview.py`의 Preview 설정 검사](../../../../workout-mcp/backend/agent_preview.py#L16). 이전에는 `live`까지 일치해야 Preview 분기에 진입했다. 명세 값인 `live-preview`를 지정하면 기본 앱에서 일반 DB와 Clerk를 초기화하는 경로로 들어갔다. 이제 Preview 런타임 표시 또는 명시적인 격리 구성으로 실행 의도를 확인한 후, 해당 분기에서 승인된 모드와 Vercel 호스트·격리 DB·Clerk 설정을 검사한다. 필수 설정 오류는 앱 초기화 전에 503으로 끝난다. 정상 운영 앱은 기존 운동 서비스를 사용하고 Agent Provider를 생성하지 않는다. 유효한 격리 구성에서 Agent 설정만 잘못되면 운동 서비스를 계속 제공한다.
- [`agent_public.py`의 `goal_targets()`](../../../../workout-mcp/backend/agent_public.py#L108)와 [`agent_engine.py`의 `_ground()`](../../../../workout-mcp/backend/agent_engine.py#L121). 이전에는 반복수 두 값이 문장 어디에든 있으면 검증을 통과했다. 이제 승인된 공개 목표 형식에서 세트·최소 반복·최대 반복·휴식을 각각 읽고 모델이 반환한 목표 필드 전체와 정확히 대조한다. 명시된 부분 목표는 그 필드만 대조한다. 필드 추가·누락 및 값 불일치는 제안 서비스와 DB 쓰기 전에 `needs_clarification`으로 응답한다. 도구 선택은 기존 Model Provider가 담당한다.

## 실패 재현 및 회귀 테스트

기능 코드보다 먼저 추가·수정한 테스트를 원본 구현에 실행했다. RED는 **실패 20건, 통과 3건, 통과 서브테스트 3건**이었다. 실패 수에는 목표값 오류 서브테스트 4건이 포함된다.

| 파일과 테스트 | 종류 및 입력 | 검증 방법과 기대값 | 실제 결과 |
| --- | --- | --- | --- |
| [`test_live_product_path_sends_canonical_message_only`](../../../../workout-mcp/tests/test_agent_preview.py#L205) | 제품 앱 통합. `live-preview`, 합성 격리 설정, 일반 DB의 합성 실패 주소, 공개 요청 변형과 비공개 문자열 혼합 요청. | 앱 수명주기, 응답, HTTP 전송 포착. 격리 DB를 사용하며 실제 `CloudflareProvider`가 공개 정규 문장으로 테스트 전송 1회. 비공개 문자열 혼합 요청은 0회. | RED에서 일반 DB용 실패 주소에 접근을 시도했다. GREEN에서 격리 앱과 예상 요청 본문을 검증했다. |
| [`test_invalid_preview_starts_neither_default_store_nor_auth`](../../../../workout-mcp/tests/test_agent_preview.py#L159) | 구성 통합 15건. 모드 누락·이전 값·잘못된 값, Vercel 표시 누락·충돌, 호스트 오류, DB·Clerk 누락·오류. 일반 DB와 일반 Clerk에는 합성 기본 설정을 동시에 지정. | 저장소 생성·초기화, OAuth·세션 검증기 생성을 감시. 네 호출 모두 0건, 앱·Agent는 구성 오류, Agent 응답 `no-store`. | RED는 15건 모두 초기화 경계를 위반했다. GREEN은 15건 모두 네 호출이 0건이었다. |
| [`test_production_keeps_workout_but_never_builds_provider`](../../../../workout-mcp/tests/test_agent_preview.py#L185) | 구성 회귀. 운영 표시와 Preview용 Agent 설정을 동시에 주입. DB는 격리 PostgreSQL. | 앱 및 운동 루틴 조회 성공, 채팅 UI 미노출, Agent 요청 차단, Provider 생성과 모델 전송 0건. | 수정 전후 통과. |
| [`test_disabled_or_bad_configuration_preserves_workout`](../../../../workout-mcp/tests/test_agent_preview.py#L122) | 구성 회귀 4건. 정상 격리 인프라에서 플래그 해제, 미지원 모델, 합성 계정 형식 오류, 토큰 누락. | 운동 앱·도구·MCP 메타데이터가 작동하고 Agent는 오류를 반환하며 모델 연결은 0건. | GREEN 4건 통과. |
| [`test_target_updates_reject_crossed_values_and_unrequested_fields`](../../../../workout-mcp/tests/test_agent.py#L243) | 격리 HTTP·PostgreSQL 통합. 4세트·8~11회·120초 요청에 ① 4세트·4~8회·120초 ② 4세트·11~8회·120초 ③ 휴식 누락, ④ 세트만 요청한 문장에 반복수 추가를 공급자 응답으로 주입. | 모델 응답 1회, 추가 확인, 응답에 제안 결과 없음, 실제 `propose_routines()` 실행 0건, DB 제안 레코드 0건. | RED에서 ①·③·④는 제안을 만들었다. ②도 제안 서비스에 도달했으며 서비스에서 역순 범위를 거부했다. GREEN에서는 네 경우 모두 서비스 실행과 신규 제안이 0건이었다. |
| [`test_matching_full_and_partial_targets_still_preview`](../../../../workout-mcp/tests/test_agent.py#L258) | 격리 HTTP·PostgreSQL 회귀. 올바른 전체 목표와 세트만·휴식만 변경 요청. | 각 요청마다 실제 제안 서비스 1회, 승인 대기, 토큰 발급, DB 제안 1건 증가. | 수정 전후 서브테스트 3건 통과. |

교차 목표값 테스트에서는 먼저 격리 앱에 공개 요청과 잘못된 도구 응답을 준비했다. 채팅 엔드포인트를 호출한 뒤 경계에서 추가 확인을 반환하고, 실제 저장 서비스의 호출 횟수와 DB 레코드 증가가 모두 0인지 확인했다. HTTP 요청 자체의 성공 여부만으로 판정하지 않았다.

## 실행 결과 및 범위

- Preview·Agent 집중 회귀는 68개 테스트와 87개 서브테스트 통과.
- 잠금 환경의 전체 Workout 회귀는 격리 PostgreSQL과 Playwright Chromium에서 216개 테스트, 114개 서브테스트 통과. P1-01·P1-02, 사용자 승인·멱등성, 초안 보존, 계정 전환·격리 테스트를 포함한다.
- 오프라인 평가기 8건 및 [고정 64문장 격리 HTTP](b1-review-offline-http.jsonl) 전수 통과. 기존 명확 32/32, 새 명확 16/16, 모호 16/16. 모호 사례의 서비스 실행·신규 제안·토큰 발급은 0건이다. 전 요청 p50 14ms, p95 32ms, 타임아웃 0건은 로컬 테스트 더블 기준이다.
- 기본 `./scripts/security-check.sh` 및 `git diff --check` 통과.
- 승인된 B 명세 및 모델 설정·도구 정의·고정 평가 문장·기대 결과 파일은 검토 대상과 동일함을 Git diff로 확인했다. 기존 모델 요청 정의와 승인된 평가 요청의 일치 테스트도 실행했다.
- 격리 DB·Clerk의 실제 리소스 소유권 및 할당량은 별도 B2 사전 확인 대상이다. 이번 검증에는 실제 Preview 배포, Gemma 호출, 외부 성능·비용 검증 또는 운영 DB 접근이 포함되지 않았다.

Vercel 환경 변수 중 하나라도 Preview를 가리키면 격리 검사부터 진행하도록 정했다. 잘못된 모드나 누락된 격리 설정도 같은 위치에서 차단할 수 있다. 목표값 대조는 모델의 추론을 그대로 보존하면서, 공개 문장의 이미 정의된 문법을 서비스 실행 전 검증에 재사용한다.
