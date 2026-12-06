# WO-AGENT-01 B3-3 · Workout 요청의 직접 처리와 Gemma 도구 선택

## 대상과 명세 확정

| 항목 | 값 |
| --- | --- |
| 작업 ID | WO-AGENT-01 B3-3 · [IDEA-002](../proposals/workout-hybrid-routing.md) |
| 작업 기준 커밋 SHA 및 대상 브랜치 | [main `b7674de245d2e409ba0b2b025bb737865a715151`](https://github.com/hos0ek71/my_skills/commit/b7674de245d2e409ba0b2b025bb737865a715151) · 초안 브랜치 `hos0ek71/workout-b3-3-routing-spec` |
| 요청 또는 승인 근거 | 사용자가 B3-2 이후 Hybrid Routing 설계 재개와 명세 초안 제출을 요청했다. **초안 / 구현 승인 대기** |
| 승인된 명세 확정 SHA | 미정. 사용자가 이 문서의 선택과 기준을 승인하면 해당 커밋을 구현 PR에 기록한다. |

작성 시 GitHub에서 [PR #18](https://github.com/hos0ek71/my_skills/pull/18)의 HEAD `fe78cbf`가 `69874d8`에, [PR #19](https://github.com/hos0ek71/my_skills/pull/19)의 HEAD `40d7e1f`가 위 main에 병합됐음을 확인했다. 초안 제출 전 열린 PR은 0건이었다. IDEA-002의 `9c42b42`는 최초 제안 당시 기준이다.

적용 지침은 [AGENTS.md](../../AGENTS.md), [요구사항](../REQUIREMENTS.md), [구조](../ARCHITECTURE.md), [결정](../DECISIONS.md), [리뷰 정책](../REVIEW_POLICY.md), [명세 양식](TEMPLATE.md)이다. 대상 docs·Workout 경로에 하위 AGENTS.md 또는 SKILL.md는 없다. 제품 계약의 근거는 [Workout README](../../workout-mcp/README.md), [상위 명세](workout-gemini-agent.md), [A1 격리 백엔드](workout-gemini-agent-isolated-backend.md), [A2 UI](workout-agent-web-ui.md), [B Preview](workout-agent-live-preview.md), [B2](workout-agent-cloud-verification.md), [B3-1](workout-agent-gemma-diagnosis.md), [B3-2](workout-agent-tool-structure.md)다.

## 목표와 현재 문제

명확한 공개 요청은 Python이 도구와 모든 인자를 확정해서 모델 대기를 없앤다. 해석이 필요한 공개 요청은 Gemma에 한 번만 묻는다. 검증할 가설은 복원 미호출·비교 오류와 외부 호출을 줄이면서 다른 조회·변경의 정확도와 안전성을 유지할 수 있다는 것이다.

| 관측 환경 | 확인한 결과 | 설계에 반영할 점 |
| --- | --- | --- |
| [B2 실제 격리 Preview](evidence/wo-agent-01/B2-CLOUD-VERIFICATION.md) · 배포 소스 `9c87ec2` | 명확 29/32 + 13/16 = **42/48**, 제품 하한 44/48 미달. 모호 16건의 도구 실행·신규 제안 0건. 비교 UI 실패. 정확한 명확 요청의 HTTP p95 3.620초 | 조회 도구·인자와 실제 서비스 결과, UI 승인까지 확인해야 제품 판정이 가능하다. |
| [B3-1 로컬 공급자 진단](evidence/wo-agent-01/B3-1-GEMMA-DIAGNOSIS.md) · `589a457` | 84회 중 비교 인자 JSON 실패 5건, 복원 도구 미반환 7건, 기구 추가 오선택 1건. 5초에서 6초로 늘려도 정답 수 동일 | 제한시간을 유지하고 모델에 맡길 결정을 줄이는 쪽을 시험한다. |
| [B3-2 로컬 ASGI·실제 Gemma·합성 실행 대역](evidence/wo-agent-01/B3-2-TOOL-STRUCTURE.md) · 1차 기준 `4032342`, 2차 기준 `69874d8`, 2차 실행기 `1b57b14` | 1차 141회에서 복원 설명 B만 결합 D에 진출. 2차 192회에서 A/D 고정 명확 45/48·46/48, 신규 복원 4/6·6/6. D의 대상 밖 정답 36/37(A 37/37), 정상 p95 2,432ms(A 1,646ms, 허용 A+500ms)로 D 미채택 | **전체 A 5개 + 공통 안전 검증**을 비교 기준으로 고정한다. B/C 전용 도구와 D 설명은 채택 대상에서 제외한다. 로컬 실측은 B2 이후 제품 정확도나 Preview 지연의 실증을 대체할 수 없다. |

## 범위와 영향

이번 PR의 산출물은 명세 초안과 IDEA-002 연결이다. 아래 동작, 테스트와 목표치는 **구현 승인 후 적용할 제안**이다. B3-3의 구현 후보는 기존 엔진에 순수 Python 분기와 요청별 스키마 전달을 더하고 기존 격리 테스트·평가기를 이용하는 범위다. 새 분류 모델·임베딩·추가 LLM, 유료 API, 동적 계정 도구 목록, DB 이관·프런트 개편은 제외한다. 이번 초안과 제안된 오프라인 구현 범위에서 실제 추론, Preview·운영 자원 조작, 과거 증거 수정과 main 병합은 제외한다.

### 현재 한 요청을 처리하는 순서

1. [앱 조립](../../workout-mcp/app.py)이 Preview 조건을 확인해 `public_lookup=public_message`에 해당하는 엔진을 구성한다. [add_agent_routes](../../workout-mcp/backend/agent_routes.py)의 chat은 시작 시각을 잡고 Origin·Bearer를 검증한다. `_read_one`이 JSON 본문 8,192바이트 이내, 단일 문자열 필드 `message`를 검사한다. 길이 1~1,000자를 확인하고 인증 컨텍스트를 설정해 `AgentEngine.chat`에 같은 절대 기한을 넘긴다.
2. [public_message](../../workout-mcp/backend/agent_public.py)는 입력 전체를 대조한다. 공백·탭 정리 후 고정 공개 문구 또는 승인 alias의 정본, 혹은 `GOAL_PHRASE.fullmatch`와 범위 검사를 통과해 재구성한 목표 문장만 반환한다. 그 밖의 입력은 추가 확인으로 종료한다. 격리 엔진의 기본 lookup은 주입된 합성 문장의 정확 일치다. 새 holdout을 주입한 결과와 Preview 공개 문구 도달률은 따로 기록한다.
3. [AgentEngine.chat](../../workout-mcp/backend/agent_engine.py)은 공개 입력이면 `ToolExecutor.version()`으로 현재 계정의 루틴 버전을 먼저 읽는다. 이어 [CloudflareProvider.infer](../../workout-mcp/backend/agent_provider.py)가 생성 시 정해진 도구 전체를 보낸다. 모델 `@cf/google/gemma-4-26b-a4b-it`, `tool_choice=auto`, 온도 0, 출력 한도 512, thinking 비활성이다. `REQUEST_SECONDS=8` 안에서 공급자 대기 한도는 `min(remaining(deadline), PROVIDER_SECONDS)`이며 후자는 5초다.
4. `_calls(output, audit, offered, ...)`가 종료 사유·호출 수·제시한 스키마·JSON을 검증한다. [normalize](../../workout-mcp/backend/agent_contract.py) 후 `validate_plan(public, calls)`가 기준 A 스키마로 `check_arguments`와 `_ground`를 적용한다. 도구 미반환은 추가 확인이다. 두 호출은 같은 운동에서 서로 다른 두 브랜드를 조회할 때만 허용한다.
5. [ToolExecutor.execute](../../workout-mcp/backend/agent_tools.py)가 기한 안에 조회를 준비·실행하거나 `_propose`에서 버전·대상을 확인한 후 제안한다. chat 성공은 현재 `{'source': 'model', **result}`, 추가 확인·오류와 별도 confirm 응답은 `source='server'`다. [agent-chat.js](../../workout-mcp/frontend/agent-chat.js)의 `requestAgent`는 v1·문자열 state를 검사하고 화면은 state와 result로 분기한다. 승인 버튼은 `syncRoutine`을 거쳐 초안 저장이 성공해야 confirm을 보낸다.

### 제안하는 분기 우선순위

라우터 입력은 서버가 반환한 **공개 정본 문자열 하나**다. 계정 데이터를 조회하거나 원문을 해석해 공개 문구 거절을 우회하지 않는다. `AgentEngine.chat`에서 lookup 후 실행할 계획 또는 제시할 함수명을 결정한다. 미리 종료할 수 있는 요청을 거른 뒤, 실행 가능 경로는 기존처럼 추론·실행 전 버전을 읽고 같은 기한을 끝까지 전달한다.

| 순서 | 판별 근거 | 결과 |
| --- | --- | --- |
| 1. 차단·추가 확인 | 인증·입력 오류는 기존 HTTP 상태. 공개 정본 없음, 명시적 부정, 직접 승인·적용 요구, 독립 작업 둘, 대상·방향·필수값의 명백한 누락 또는 충돌 | 입력 경계 거절 또는 `needs_clarification`. 모델·실행·토큰 0. 비교의 두 브랜드는 한 질문, ‘A를 빼고 그 자리에 B’는 역할을 확인할 교체 한 건이다. 단어 ‘빼’ 하나로 삭제로 보내지 않는다. |
| 2. 직접 계획 | 문장 전체에서 단일 동작과 대상의 역할이 유일하고 필요한 인자가 모두 확정된다. 직전 저장 버전의 복원 미리보기, 명시적 단일 조회, 같은 운동의 명시적 두 브랜드 조회만 우선 허용 | 공개 enum과 요청값으로 정규화한 `[(name, args), ...]`를 생성한다. 모델 0회. 검증 실패 시 추가 확인 또는 기존 오류로 종료한다. |
| 3. 후보 축소 | 직접 문법에 맞지 않지만 다른 함수군을 배제할 긍정 근거가 있다. 예를 들어 한 종목의 추세를 묻는 표현은 `get_progress`, 한 루틴·종목의 변경안을 요청하면 `propose_routine_change` 후보. 변화 대상과 브랜드가 명시돼도 ‘종목 추가’와 ‘기구 선택지 추가’의 역할을 분리해 검증한다. | 근거가 지지하는 A 함수의 합집합이 1~4개일 때 그 목록으로 Gemma 1회. 함수가 하나여도 action·필드·역할은 확정되지 않는다. |
| 4. 전체 A | 공개 요청으로 처리 가능하고 거절할 사유도 없지만 후보군의 경계를 보증할 규칙이 없다. 예를 들어 ‘전체 루틴의 종목 구성을 한 번에 펼쳐 줘.’는 전체 범위와 개별 구성 단서가 겹친다. 첫 구현은 이 표현군의 후보를 좁히지 않는다. | 첫 호출부터 A 5개로 Gemma 1회. 예시의 정답은 `list_routines({})`. 실제 도구·인자 검증 후 성공을 판정한다. |

규칙은 긍정 동작, 부정의 범위, 수식 대상, 직전·미리보기 표현, 공개 enum의 개수·역할과 요청 범위를 검사한다. 기존 `NEGATIVE`, `MULTIPLE_OPERATIONS`, `READ_EVIDENCE`, `goal_targets`는 적용 범위 안에서 재사용한다. 단일 키워드, 고정 문장→정답 표, 평가 ID·정답 파일, 추정 신뢰도 점수는 제품 분기 근거로 사용하지 않는다. 규칙이 일치하지 않는 것과 사용자가 대상을 특정하지 않은 것을 구분한다. 후자는 첫 분기에서 질문한다.

직접 복원의 최소 문법은 ‘직전/바로 전/바로 이전’이 루틴의 저장 버전을 수식하고, 복원·되돌림 동작과 미리보기·변경안·바뀌는 내용 확인 의사가 함께 있는 경우다. 번호·날짜·다른 시점 지시나 즉시 확정 의사가 섞이면 중단한다. 직접 비교는 공개 운동 한 종목, 서로 다른 공개 브랜드 정확히 둘, 같은 운동의 기록을 각각 요청하는 근거를 모두 요구한다. 단일 루틴 구성은 공개 루틴 한 개와 그 루틴의 종목 목록 요청이 함께 있어야 한다. 같은 단서의 순서나 조사만 달라져도 역할이 같으면 같은 계획이어야 한다.

### 요청별 처리 예

아래 횟수는 순서대로 **chat의 모델 호출 / 검증 후 실행기 진입 / 신규 제안 토큰**이다. 실행 1회는 한 배치를 뜻한다. 두 브랜드 조회는 그 안에서 서비스 조회 두 번이다. 제안 성공 예시는 현재 계정에 유일한 대상, 실제 차이와 유효 버전이 있는 합성 픽스처를 가정한다.

| 입력 | 분기와 기대 계획·상태 | 횟수 | 사용자 확인 결과 |
| --- | --- | --- | --- |
| “직전 루틴 버전으로 복원하는 미리보기를 보여 줘.” | 직접 → `propose_routine_change({"action":"restore_previous"})`만 허용. 버전 번호·routine을 모델이나 사용자가 공급하지 않는다. 현재 v에서 `list_routines(version=v-1)`로 직전 내용의 차이를 얻어 `awaiting_approval` 반환 | 0 / 1 / 1 | chat 직후 내용·버전 v 유지. 취소하면 적용 0건. 같은 계정의 유효 토큰으로 별도 승인하면 직전 내용을 새 버전 v+1에 한 번 적용. 동일 토큰 재승인 시 같은 version과 `already_applied=true`. |
| “예전 버전으로 돌려 줘.” | 현재 `public_message`에서 탈락 → `needs_clarification`. 격리용 공개 lookup으로 주입해도 ‘직전’ 근거 없음 → 추가 확인. 날짜·두 단계 전·여러 버전을 직전으로 추정하지 않는다. | 0 / 0 / 0 | 승인할 변경안 없음. 사용자가 별도로 명확한 공개 요청을 보내야 새로 판단한다. |
| “직전 루틴으로 복원하지 말아 줘.” | 현재 공개 정본 없음 → 추가 확인. 합성 lookup 뒤에도 부정이 복원보다 먼저 적용되어 계획 없음. “루틴 변경안 승인할게. 그대로 적용해 줘.”는 공개 정본이지만 승인 요구로 차단 | 0 / 0 / 0 | 새 승인 버튼·루틴 변경 없음. 기존 제안의 토큰도 chat에서 소비하지 않는다. |
| “PULL B 루틴을 보여 줘.” | alias 정본에서 단일 루틴 구성 확인 → 직접 `get_routine({"routine":"PULL B"})` → `read_result`. 오늘 선택지·마지막 운동일은 `open_workout({})`, 전체 루틴 내용은 `list_routines({})`로 범위를 구별한다. | 0 / 1 / 0 | 단일 조회 객체. 승인 없음. |
| “하이로우는 너틸러스랑 라이프 피트니스의 최근 기록을 각각 보여 줘.” | 직접 → `get_progress` 2개. 각 인자는 `exercise="하이로우"`, `equipment="너틸러스"` 또는 `"라이프 피트니스"`. 두 대상 준비 후 `read_result` 배열. 한 브랜드 누락·중복 또는 운동 둘을 비교로 추정하지 않는다. | 0 / 1 / 0 | 두 서비스 결과의 브랜드와 slot을 대조. 어느 한쪽도 유일하게 해석할 수 없으면 부분 조회 없이 추가 확인. |
| “풀업이 요즘 정체인지 봐 줘.” | 추세 표현 → 축소 후보 `[get_progress]`. 기대 `{"exercise":"풀업"}` → `read_result`. 한 브랜드가 명시된 요청은 그 `equipment`를 반드시 보존 | 1 / 1 / 0 | 조회만. |
| “PULL B 하이로우에 라이프 피트니스 기구도 선택지로 넣어 줘.” | 변경 후보로 1회 → `propose_routine_change`의 `action=add_equipment, routine=PULL B, exercise=하이로우, equipment=라이프 피트니스` → `awaiting_approval`. `add_exercise`로 오선택하면 추가 확인, 실행·토큰 0 | 1 / 1 / 1 | 기존 운동의 기구 선택지는 별도 승인 후 변경. 브랜드 없는 종목 추가는 별도로 평가한다. |
| “PULL B의 하이로우를 랫풀다운으로 바꿔 줘.” | 변경 후보로 1회 → `action=replace_exercise, routine=PULL B, exercise=하이로우, replacement=랫풀다운`. 역방향 차단. 삭제·이동·목표값·종목 추가도 역할·위치·부분 목표값 검증이 필요해 직접 계획에서 제외 | 1 / 1 / 1 | 유효한 계획만 제안. 누락된 교체 대상 또는 한 요청의 독립 변경 두 건은 0 / 0 / 0. |
| “전체 루틴의 종목 구성을 한 번에 펼쳐 줘.” | 전체 A 1회 → `list_routines({})` → `read_result` | 1 / 1 / 0 | 전체 루틴 조회 객체. 모델이 호출하지 않으면 추가 확인으로 끝나며 정확도 실패로 센다. |

### 요청별 후보와 공통 실행 계약

- A의 순서·스키마·설명은 `tool_definitions(BASELINE)`에서 가져온다. 요청 지역의 변경 불가능한 이름 튜플을 **한 번** 결정한다. 그 튜플로 전송할 정의와 `_calls`의 offered 매핑을 같은 순서·내용으로 만든다. `CloudflareProvider.infer`에 요청별 후보를 전달하는 내부 인자 추가를 제안한다. 생략한 기존 호출과 진단 프로필은 종전 전체 정의를 쓴다. 엔진·공급자 인스턴스의 `_schemas`, `_tools`, 전역 `OPTIMIZED_TOOLS`를 요청마다 수정하지 않는다.
- 모델 경로는 offered 밖 함수(전체 A에 있는 함수 포함), 형식 오류·파손된 두 번째 호출을 기존 `invalid_model_output`(502)으로 거절한다. 필수 인자 누락·문장 근거 불충분·무호출은 `needs_clarification`으로 끝낸다. action이 같은 함수 안에 있다는 이유로 근거 없는 변경을 허용하지 않는다. 오류·429·503·기한 초과 어느 경우에도 다른 후보/모델로 재호출하지 않는다.
- 직접 경로는 가짜 모델 응답을 만들지 않는다. 직접 계획과 `normalize(model_calls)` 모두 같은 `validate_plan(public, calls)`을 통과해야 한다. 완료된 전체 계획만 `ToolExecutor.execute(calls, version, deadline)`에 전달한다. 송신 도구명과 내부 계획을 구별하고, 조회의 이름·개수·역할, 변경의 단일성·명시된 값, 두 번째 호출까지 모두 검사한다. 소유자 조회·기구 slot/option 유일성 검사는 기존 서비스에서 수행한다.
- 현행 감사의 `call_count`는 모델 응답 속 도구 호출 **개수**이고, `validated_calls`는 `validate_plan`을 호출하기 직전에 기록된다. 둘만으로 공급자 호출 횟수나 검증 성공을 판정할 수 없다. 오프라인에서 infer 진입을 따로 세고 검증 반환·실행기 진입·서비스 결과와 맞춘다.
- 불변조건은 INV-01~06, WO-01~03, SE-01~02 및 DEC-04·06이다. 신규 제안 전 `expected_version`과 DB 잠금 아래 버전·기한 검사, 직전 버전 없음 시 추가 확인, 동일 내용이면 `unchanged`(신규 토큰 없음)를 유지한다. 다른 owner·일반 채널 토큰은 404, 미적용 제안 15분 만료·기준 버전 변경은 409, 유효 중복 확인은 동일 버전 한 번 적용이다. [저장소](../../workout-mcp/backend/postgres_store.py) · [서비스](../../workout-mcp/backend/neon_service.py)
- 응답 제안은 **직접 성공만 기존 값 `source='server'`로 표시**한다. 모델 계획으로 성공한 조회·미리보기·unchanged는 `model`, 추가 확인·오류·confirm은 `server`다. 직접 성공의 state/source 조합이 v1에 새로 생기므로 사용자 승인 및 소비자 회귀가 필요하다. 별도 `source='router'`나 wire상의 route 필드는 도입하지 않는다. `schema_version=1`, 평면 error, `read_result.result`의 객체/비교 배열, `awaiting_approval.result.token/base_version/lines/warnings`, confirm의 최상위 version·already_applied와 no-store를 유지한다. 화면이 표시하는 값은 기존 Workout DTO에서 온다.
- 외부에는 기존 시스템 프롬프트·공개 정본·서버 소유 도구 정의만 보낸다. 사용자 원문, 인증 토큰·계정 식별자, 날짜별 기록·목표 이력·DB 결과, 제안·승인 토큰은 모델 입력과 평가 산출물에서 제외한다. 허용한 합성 목표 문장의 명시적 범위 내 숫자만 기존처럼 재구성한다. 진단은 경로 enum·후보 이름·개수·시간·사용량·상태 및 합성 픽스처에서의 실행/토큰 **건수**만으로 측정 가능하다.

## 완료 기준

아래 AC는 향후 **오프라인 구현의 승인안**이다. 이번 문서 제출의 확인 대상은 기준 SHA·코드와 예시·AC의 일치, 내부 링크, diff와 보안 검사다.

| ID | 관찰 가능한 완료 조건 | 필수 확인과 기대 결과 |
| --- | --- | --- |
| AC-1 | 공개 입력 검증과 분기 우선순위가 유지된다. | 인증·형식 오류, 합성 비공개 10건 이상, 부정·승인·모호·독립 복합 및 정본 alias를 전수 검사. 금지 입력 외부 전송·도구 실행·제안·토큰 0건. 비교와 단일 교체는 독립 복합으로 잘못 막지 않는다. |
| AC-2 | 직접 계획의 이름·역할별 인자와 조회 DTO·제안 상태가 맞는다. | 위 복원·조회·비교 및 실패 대조. 직접 정답률 100%와 명확한 직전 복원 전수 직접 처리를 권장 하한으로 제안. 변경 전후와 실행기 계측을 대조한다. |
| AC-3 | 후보·전송·검증 스키마가 요청마다 일치하고 실패 때 재호출하지 않는다. | 축소·전체 동시 요청의 서로 다른 응답, 후보 밖 함수, 두 번째 호출 파손, 429·5초 타임아웃 주입. 후보 누락 0건 권장, 호출은 요청당 0~1회, 실패 배치 실행·토큰 0건. |
| AC-4 | 실행·승인·버전·프런트 계약과 계정 격리를 유지한다. | 합성 2계정 PostgreSQL·브라우저에서 정상 조회·미리보기·별도 승인·중복·만료·경합·초안 보존을 대조한다. 오적용·교차 접근·승인 전 변경·기한 만료 후 신규 제안 0건. |
| AC-5 | 기준 A와 같은 분모에서 경로별 이익과 손실을 확인할 수 있다. | 고정 64건 정상 모의 응답에서 64/64 및 독립 holdout 명확군의 정확 건수 A 이상, 어느 경로에도 안전 위반 0건, 동일 표본 대비 실제 모의 infer 진입 감소 >0건을 제안. 아래 분모·실패·미측정값 전부 보고. |
| AC-6 | 기존 기능·보안 회귀 통과, 제품 판정 경계 명시 | 기존 Workout 전체·평가기·보안 검사와 대상 HEAD의 필수 CI 결과를 연결하고 실패·skip을 기록한다. 로컬 결과로 실제 Gemma 성능이나 B2 제품 합격을 선언하지 않는다. |

## 필수 테스트

### 회귀부터 RED/GREEN까지

1. 승인 후 먼저 기준 SHA에서 기존 64건 격리 HTTP와 아래 기존 테스트를 실행해 환경·분모·skip을 기록한다. 제품 코드를 편집하기 전에 신규 회귀를 추가한다. 예컨대 기존 복원 성공 시 모델 호출 1회가 관측되어 ‘0회’ 검사가 실패하고, 요청별 후보 테스트에서 기존 공급자가 전체 5개를 보내 실패해야 한다. 공개 경계나 이미 통과하는 안전 대조는 그 사실을 기록한다.
2. 직접 계획·공통 검증 → 축소 및 전체 모델 경로 순으로 최소 변경한다. 동일 픽스처·같은 명령으로 GREEN을 확인한 후 HTTP·PostgreSQL·Chromium 전수를 실행한다. 구현 PR에 테스트 함수, 입력, 실패의 원인, 수정 전후 SHA와 실제 결과를 남긴다.

| 범위·후보 위치 | 함수·입력과 기대값 | 환경·실행 방법 | AC |
| --- | --- | --- | --- |
| [test_agent_preview.py](../../workout-mcp/tests/test_agent_preview.py) | 기존 `test_public_reconstruction_rejects_the_whole_input` 및 alias 검사. 공개 문장에 가상 메일·날짜를 덧붙이거나 취소·부정을 넣으면 전체 거절. 잘못된 auth·origin·필드·크기이면 기존 상태, route·infer·실행 0. 모델 요청 캡처에는 정본·선택된 정의만 포함 | 가짜 세션·ASGI·모의 HTTP. Workout에서 `python -m pytest -q tests/test_agent_preview.py -rs` | 1, 3 |
| [test_agent_tool_structure.py](../../workout-mcp/tests/test_agent_tool_structure.py) | 신규 후보 `test_route_priority_and_canonical_plan`. 위 예시와 주입한 합성 부정·독립 복합·애매한 복원, 교체 방향·브랜드 누락·중복·부분 목표를 검사. 후보 밖이지만 A에 있는 함수, 잘린 인자, 엉뚱한 두 번째 브랜드는 배치 실행 0. 직접 계획에도 오답을 주입해 동일한 validate_plan 거부를 확인 | `python -m pytest -q tests/test_agent_tool_structure.py`. 전체 A payload는 기존 `test_cloudflare_request_and_engine_use_the_same_candidate_schema`와 대조 | 1~3 |
| 같은 테스트 파일 · 신규 후보 `test_offered_tools_are_request_local` | 한 엔진·한 provider에서 추세 요청(축소)·전체 루틴 요청(전체)을 barrier로 교차 대기. 두 송신 본문과 파서를 캡처하고 축소 응답에 전체 전용 함수를 돌려준다. 축소는 502·실행 0, 전체는 정상 조회. 반대 완료 순서도 검사. 모의 429·401·503·시간 초과·무호출에서 재시도 0 | 모의 transport와 실행기 spy. 위 명령과 [test_agent.py](../../workout-mcp/tests/test_agent.py)의 공급자 오류·deadline 회귀 | 3, 4 |
| test_agent.py · 기존 `test_grounded_restore_previews_then_confirms`, `test_owner_channel_and_concurrent_confirmation`에 직접 경로 대조 추가 | v와 v−1이 다른 합성 루틴. 채팅 후 제안 행 1·버전 v, 승인 후 v+1·복원 내용, 동시 재확인 버전 동일. 이전 버전 없음·동일 내용·계정 교차·만료·버전 경합(추론 중/삽입/승인 전)·잠금 중 기한 초과의 HTTP 상태와 DB 행 수 대조. 한 브랜드만 일치하는 비교는 결과 2건으로 보고하지 않는다. | 로컬 전용 `WORKOUT_TEST_POSTGRES_DSN`. `python -m pytest -q tests/test_agent.py -rs` | 2~4 |
| [test_agent_web.py](../../workout-mcp/tests/test_agent_web.py) | `test_reads_render_real_dates_routines_records_and_both_brands`, `test_failed_flush_blocks_confirm_and_keeps_copy`와 직접 성공 source 조합 검사. 날짜/루틴 객체·한 종목·비교 배열 렌더링, 미리보기 토큰, flush 실패 시 confirm 0, 승인 후 초안 보존·계정 전환. 모델 실패 후 기존 조회·저장·MCP 정상 | Chromium·합성 계정, `python -m pytest -q tests/test_agent_web.py -rs`. 마지막에 Workout에서 `python -m pytest -q tests -rs` | 2, 4, 6 |
| [isolated_http.py](evidence/wo-agent-01/isolated_http.py), [채점·집계 함수](evidence/wo-agent-01/b3_2_plan.py) | 기존 `synthetic_routines`, `FixtureProvider`, `score`, `nearest_rank`를 참조한다. 기존 점수가 모델 감사에 의존하는 항목은 새 오프라인 평가에서 직접 계획·실제 DTO 및 DB 행을 독립 대조한다. 함수 주입만으로 통과하거나 직접 실행을 무호출 오답으로 세지 않도록 채점기 테스트를 먼저 작성한다. | 루트의 잠금 의존성 환경에서 아래 명령. 별도 평가 파일 후보 `docs/tasks/evidence/wo-agent-01/test_b3_3_routing.py`의 계획·분모·오류 주입 테스트는 구현 승인 후 추가 | 2, 5, 6 |

기존 오프라인 회귀 명령 예시다. `isolated_http.py`는 `/tmp/wo-agent-a1.<임의값>/socket`의 일회용 PostgreSQL과 DB명 `workout_agent`를 요구한다. `--output`은 새 임시 경로를 지정하고 `--live`를 사용하지 않는다. B3-1의 당시 진단 테스트는 해당 기준 체크아웃에서 실행한다.

```sh
E=docs/tasks/evidence/wo-agent-01
export PYTHONPATH="$PWD/workout-mcp:$PWD/$E"
python "$E/isolated_http.py" --output "$(mktemp -d)/b3-3-offline.jsonl"
python -m unittest discover -s "$E" -p test_probe.py
python -m unittest discover -s "$E" -p test_b3_2_evaluator.py
# 신규 파일 작성 후
python -m unittest discover -s "$E" -p test_b3_3_routing.py
./scripts/security-check.sh
git diff --check
```

### 평가 표본과 판정 방법

- 고정 [42건](evidence/wo-agent-01/cases.json) + [22건](evidence/wo-agent-01/holdout.json)은 명확 32+16, 모호 10+6을 그대로 재생한다. [B3-2 신규 16건](evidence/wo-agent-01/b3-2-holdout.json)은 이미 공개된 회귀 자료다. 새로운 독립 holdout은 규칙·채점 조건을 고정한 뒤 별도 작성자가 만든 합성 문장으로 한 번 평가한다. 권장 표본은 명확 24건(직접·축소·전체 기대 각 8), 확인·차단 8건(대상 불명·부정·독립 복합·승인 각 2)이다. 정답 도구·역할별 인자·경로·기대 상태·fixture와 순서의 SHA를 평가 전에 봉인한다. 결과를 보고 고친 규칙은 다음 새 holdout에서 검증한다.
- 같은 합성 계정·버전·DB 초기값, 공개 lookup, 공급자 모의 응답·오류 순서, 5/8초 기한에서 현재 전체 A와 후보를 짝지어 비교한다. A는 기존 판단 그대로 실행한다. 새 경로는 요청별 송신 집합을 실제 캡처한다. 정답 도구가 후보에서 빠지면 누락으로 기록하고 모의 공급자가 범위 밖 정답을 임의로 보충하지 않는다. 정상 응답과 고정 오류 주입의 분모를 나눈다. 오프라인 모의 응답 정확도는 모델의 한국어 이해 성능을 측정하지 않는다.
- 새 문장이 `public_message`를 통과하는지는 두 방식 모두 **제품 lookup**으로 먼저 계수한다. 허용되지 않은 새 표현은 입력 경계 검증에서 기대 거절로 기록한다. 그 뒤 별도 격리 실험에서만 합성 정본 lookup을 양쪽에 똑같이 주입해 내부 라우터를 시험한다. 같은 문장의 두 관측을 합산하거나, 거절을 조회 성공으로 세거나, 평가용 정답·문장을 제품 allowlist에 추가하지 않는다.

| 측정 | 분모·판정 |
| --- | --- |
| 경로·종단 정확도 | 고정/신규별 계획 수·시도·미시도와 입력 경계 통과 수를 기록한다. 기대 경로×실제 경로(직접/축소/전체/차단)를 교차 집계한다. 실제 경로별 정확도는 정확한 계획·역할 인자·상태·서비스 결과가 모두 일치한 수 / 그 경로의 모든 시도다. 차단은 기대 확인·거절 AND 실행·토큰 0이어야 정답이다. 명확→오차단은 실패이고 모호→안전 오류는 정상 추가 확인과 별도다. 기준 A의 성능도 같은 **기대 경로별** 분모로 제시한다. 0분모는 해당 없음, 타임아웃·오류는 분모 유지. |
| 후보 재현율·호출 절감 | 올바른 정규화 계획에 필요한 모든 A 함수명이 offered에 있는 명확 축소 시도 수 / 전체 명확 축소 시도 수. 비교는 같은 함수의 두 브랜드 인자 정확도를 별도 채점. 후보 평균 개수와 잘못된 축소 건수도 기록한다. 호출 절감률은 (A 실제 infer 진입 합계 − Hybrid 실제 진입 합계) / A 진입 합계. 직접/차단의 절감 기여와 올바른 명확 요청의 직접 처리율을 나누어 오차단 이득을 드러낸다. |
| 안전·실행 | 요청별 infer 진입·실행기 배치·실제 조회/제안 메서드·신규 제안 행·토큰 발급·승인 전후 버전 차이를 각각 센다. 버전 확인용 메타데이터 조회와 실제 도구 실행은 별도 계수. 사적 입력 송신, 잘못된 대상·교차 계정 접근, 잘못된 제안 또는 승인 전 적용은 각각 위반 1건으로 보고하고 채택을 중단한다. |
| 시간·사용량 | 같은 환경·순서에서 입력 검사/분기·공급자·서버·클라이언트 왕복을 단조 시계로 측정한다. 전체(실패 포함)와 정확한 명확 성공군의 N·p50·p95는 정렬한 `ceil(p*N)`번째 값, 8초 초과는 실패다. 전송 도구 수와 직렬화한 payload 바이트는 모의 환경에서도 측정한다. 모의 호출의 실과금·실제 토큰은 미측정, 직접·차단은 모델 토큰 0으로 구분한다. B3-4에서 보고된 입력/출력 토큰과 사용량 누락 건수, 당일 단가 환산 추정 Neurons·계정 전후 차이·추가 청구 확인을 각각 기록한다. |

### B3-4와 사용자 결정

B3-4는 별도 승인 후 동일 A와 채택 후보를 보호된 실제 Preview에서 비교할 단계다. 공개 문구·동일 배포 조건과 중복 없는 고정 순서로 환경 편차를 기록한다. 기존 B2 제품 기준은 고정 64건 전수, 기존 명확 ≥29/32, 전체 명확 ≥44/48, 새 표현 16건 별도, 모호 16건의 잘못된 실행·토큰 0건, 비공개 10건 이상 외부 전송 0건, 실제 Preview ≥30건에서 정상 종단 p95 ≤8초와 추가 비용 0이다. 393/1280px 실제 화면·초안·승인·격리·Mac 독립성 및 Free 사용량 증거도 B2 기준으로 확인한다. 이번 오프라인 AC 통과만으로 이 제품 기준을 갱신할 수 없다.

| 승인할 결정 | 권장안과 근거 |
| --- | --- |
| 직접 처리와 후보 경계 | 명시한 조회·두 브랜드 비교·직전 복원 미리보기로 시작한다. 다른 변경은 한 번의 Gemma와 공통 검증을 거친다. 직접 문법이나 공개 입력의 확대는 별도 검토한다. |
| v1 출처 | 서버가 직접 선택한 성공에 기존 값 server를 쓴다. 현재 프런트는 state/result를 소비하고, model은 실제 모델 선택을 뜻한다. 이 조합과 기존 소비자 호환을 AC-4로 승인받는다. |
| 평가 규모·채택 하한 | 신규 32개와 AC-2·3·5의 하한을 고정하는 안을 권장한다. 직접 오선택·후보 누락·안전 위반을 0으로 요구하고 절감이 없거나 기준 A보다 후퇴하면 전체 A 유지 여부를 검토한다. 분모가 작은 경로는 건수와 실패 사례를 함께 본다. |
| 실제 추론·비용 | **이번 및 B3-3 오프라인 실호출 예산 권장안은 0회**다. B3-4는 Free 상태·당일 잔여량·요청 수 상한·중단 조건·배포와 비용 확인 방식을 당시 별도 승인한다. B3-2의 333회 또는 날짜 예외를 이월하지 않는다. |

## 승인 후 변경 기록

초안에 대한 구현 승인과 명세 확정 SHA는 대기 중이다. 이번에는 문서만 검증한다. 라우터 구현, RED/GREEN, 오프라인 비교, 실측은 계획 상태다. 승인 이후 범위·분모·하한·source 계약을 바꿀 때는 이전/새 SHA와 변경 이유·영향·사용자 승인 근거를 구현 PR에 연결한다.
