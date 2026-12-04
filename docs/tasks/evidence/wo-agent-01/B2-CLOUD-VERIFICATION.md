# WO-AGENT-01 B2 · 격리 클라우드 사전 확인과 로컬 회귀

**종합 판정 `BLOCKED / NEEDS VERIFICATION`.** 승인받은 정적 초기 배포와 보호된 Workout Preview 배포는 READY다. Clerk Development 두 계정의 로그인, 합성 운동 저장과 계정 분리를 검증했다. 같은 Cloudflare 계정 확인과 당일 잔여 Neurons 대조가 남아 실제 Gemma 실측을 시작하지 않았다.

| 항목 | 값 |
| --- | --- |
| 기준 main 및 로컬 코드 검증 SHA | `5f2278a694482f582daee61f5c98aa218a1bf84e` |
| B1 검토 HEAD · 이전 승인 명세 | `a6d0b520edc5ceb8890be3680fa2b0711930f82f` · `52568ea0bd22a7564e62f67c0e04317ef797a3c1` |
| B2 명세 | [workout-agent-cloud-verification.md](../../workout-agent-cloud-verification.md) · `e850188ff0ef411665dfd91142dfa9160d913556` |
| 정적 초기 배포 | 별도 `workout-agent-preview`의 Production 대상, 승인 1회, READY. 배포 ID SHA-256 접두사 `27166b56156a`. |
| Workout Preview | READY · 소스 `9c87ec27dcb96c4973142d10cb2272757d1f3c88` · 배포 ID는 로컬 근거에서 보존 |
| 신규 클라우드 자원 · 환경변수 변경 · 실제 추론 요청 | 전체 B2 기준 격리 Vercel 1개, Neon Free 1개, Preview 변수 6개. 이번 단계의 추가 설정은 임시 빌드 설정 복원이며 실제 추론 0건 |

## 실제 계정과 자원 확인

| 대상 | 실제로 확인한 증거 | 진행 상태와 남은 조건 |
| --- | --- | --- |
| Workers AI | 사용자 확인 시 Workers Free 활성, Paid 미가입, 결제수단 없음, 일일 사용량 696.87/10,000, 잔여 9,303.13 Neurons. 도구에서는 토큰 검증과 로컬 계정 모델 카탈로그 GET HTTP 200, 승인 모델 등록을 확인했다. 계정 상세·구독은 HTTP 403이었다. | 사용자 대시보드 계정과 로컬 설정의 일치 및 추론 직전 UTC 당일 잔여량 대조가 남았다. 기존 Provider는 AI Gateway를 거치지 않는 공식 계정 REST 경로를 사용한다. |
| Vercel | 이미 인증된 CLI와 팀 API로 Hobby 활성 상태를 확인했다. 별도 `workout-agent-preview`는 Git 미연결이며 공유 변수와 연결된 서비스가 0개였다. 실제 Workout Preview는 READY이고 비인증 요청은 302였다. | **격리 배포 확인.** 정적 배포 후 FastAPI, `workout-mcp` 루트, 시스템 변수 자동 노출, Standard Vercel Authentication과 Preview 전용 설정 6개를 재조회했다. Hobby 사용량 항목 6개가 한도 이내다. |
| Neon | Free 조직을 확인했다. Neon API 직접 생성은 Vercel 관리 조직이라는 제한을 반환했다. 기존 Vercel Marketplace 설치의 `free_v3`에서 `workout-agent-test`를 새로 만들고 프로젝트 자동 연결·환경 pull을 끈 상태를 확인했다. | **격리 DB 준비 완료.** 운영 프로젝트와 다른 프로젝트이고 부모·복원 원본이 없는 초기 브랜치 1개에서 사용자 테이블 0개를 확인했다. 전용 DSN만 격리 프로젝트 Preview에 등록했다. 운영 DB에 접속하지 않았다. |
| Clerk | 사용자가 독립 Development 인스턴스와 합성 계정 2개 생성을 확인했다. 테스트용 공개 키의 호스트와 발급자가 일치했고, 공개 JWKS HTTP 200 및 RSA 키를 확인했다. 운영의 공개 MCP 보호 자원 메타데이터와 발급자도 달랐다. | **실제 로그인 확인.** 393px·1280px Chromium에서 Clerk Development의 공식 테스트 이메일 인증으로 두 세션을 발급받았다. Clerk Secret Key 없이 실제 JWT로 운동 API가 HTTP 200을 반환했다. AI 루틴 변경 토큰 검증은 미실행이다. |

계정 ID, 토큰, 비밀값은 정제 자료에서 제외했다. [Cloudflare 구독 화면](https://developers.cloudflare.com/billing/understand/how-billing-works/) · [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [Neon Free](https://neon.com/docs/introduction/plans) · [Clerk 개발 인스턴스](https://clerk.com/docs/guides/development/managing-environments)

### 최초 Preview 배포의 서버 측 분류

1. `--target preview`를 지정한 CLI는 새 프로젝트의 첫 배포가 Production으로 분류된다는 오류로 종료했다.
2. Vercel REST 문서에 따라 Preview 기본값을 사용하도록 `target` 없이 새 테스트 프로젝트를 명시했다. 깨끗한 기준 커밋에서 추출한 `workout-mcp` 파일 55개를 각각 Git blob과 대조했다. Agent 플래그를 끈 상태였고, Cloudflare 값은 등록하기 전이었다. API는 배포를 생성했으나 즉시 `target=production`으로 반환했다.
3. 배포가 새 테스트 프로젝트에 속함을 확인한 뒤 취소했다. 최종 상태 `CANCELED`, `aliasAssigned=false`이며 후보 별칭의 조회 결과는 404였다. 프로젝트 메타데이터에는 취소한 시도가 Production 대상으로 남아 있다. Production 범위의 변수는 0개였고, 운영 프로젝트 배포·변경 및 운영 DB 접근은 0건이다.

같은 첫 배포 문제는 Vercel 공개 이슈에서 Git 연동과 REST 요청으로도 재현됐다. [Vercel REST의 Preview 기본값 설명](https://vercel.com/docs/rest-api/deployments/create-a-new-deployment) · [Vercel 이슈 #17069](https://github.com/vercel/vercel/issues/17069)

### 승인받은 정적 초기 배포와 실제 Workout Preview

1. 사용자는 독립 테스트 프로젝트에서만 정적 `index.html`의 Production 초기 배포 1회를 별도로 승인했다. 배포 전 Production 범위 변수, 팀 공유 환경변수, 외부 서비스 연결, Git 자동 배포 연결이 모두 0개이고 보호 정책이 Standard임을 확인했다. 정적 빌드 중 시스템 환경변수 자동 노출과 자동 도메인 승격 설정을 임시로 끄고 `--skip-domain`을 지정했다.
2. 정적 배포는 READY다. 원격 소스 목록에는 `src/index.html`만 있다. 파일 SHA-256은 `f05db08a22c01deab79dc57f042bb57a6ba73194a51c809cffd03b49b6e615d8`다. 서버·API·DB·Clerk·Cloudflare 연결과 앱 데이터가 없는 페이지다. 생성된 배포 URL의 비인증 요청은 302였다.
3. 테스트 프로젝트의 FastAPI·`workout-mcp` 루트·시스템 변수 설정을 복원했다. Workout은 `--target preview`로 제출했고 API에서 Preview 분류와 READY를 확인했다. Git의 파일 55개를 제출 전에 모두 대조했고, Vercel이 보관한 파일 54개의 SHA-1은 Git 원문 바이트와 일치했다. CLI가 생략한 파일은 `.gitignore` 한 개다.
4. 보호 정책을 유지한 상태에서 프로젝트의 기본 Development OIDC 신원으로 런타임을 검사했다. 비인증 `/app`은 Vercel 인증으로 302, 인증된 `/app`과 MCP 보호 자원 메타데이터는 200이었다. 메타데이터의 생성 호스트와 Clerk 발급자는 격리 설정과 일치했다. Clerk 토큰 없는 운동 API는 401, AI 비활성 설정의 채팅 API는 404였다. 격리 Neon에서 앱 초기화로 생성된 Workout 테이블 6개를 확인했다.
5. 기존 추론 자격증명으로 Cloudflare의 읽기 전용 GraphQL을 확인했지만 계정 조회 권한 오류가 반환됐고, 구독 API는 403이었다. 기존 사용자 확인은 보존했고 오늘 UTC의 같은 계정과 잔여량 대조를 기다리고 있다. Preview에 Cloudflare 비밀값이 등록된 상태는 아니며 Agent는 비활성이다.

### 무료 사용량 예산

공식 기준은 Free 일일 **10,000 Neurons**, 매일 **00:00 UTC / 09:00 KST** 초기화다. 승인 모델 단가는 입력 100만 토큰당 **9,091**, 출력 100만 토큰당 **27,273 Neurons**다. 공식 모델 페이지의 Function Calling과 Chat Completions 호환 경로를 대조했다. [Workers AI 요금](https://developers.cloudflare.com/workers-ai/platform/pricing/) · [한도](https://developers.cloudflare.com/workers-ai/platform/limits/) · [승인 모델](https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/) · [REST 경로](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/)

고정 64건, 기본 연결 확인 1건, 두 화면 폭의 조회·분석·비교·제안 최대 8건, 독립 실행 확인 1건으로 공개 추론 **최대 74건**을 계획했다. 승인·저장 및 비공개 입력은 추론을 호출하지 않아야 한다. 비공개 입력 부정 사례 10건이 예기치 않게 이 경계를 통과했을 경우의 여유량을 합쳐 84건으로 잡았다. 호출당 입력 2,048토큰과 출력 최대 512토큰 가정으로 74건 약 **2,411 Neurons**, 여유량을 포함하면 약 **2,737 Neurons**다. 실행 전 같은 UTC 날짜의 잔여량을 재확인할 때 약 **2,800 Neurons**를 계획 기준으로 쓴다. 입력 가정과 여유량은 예상치이며 실제 사용량·과금이나 강제 상한을 의미하지 않는다. 기존 2,500 Neurons 추정에 기본 연결과 독립 실행 확인 및 부정 사례 여유량을 반영했다.

## 제품 경로와 검증 방법

`/app` 브라우저는 Clerk 세션의 Bearer와 현재 Origin으로 Vercel의 `/api/agent/chat`을 호출한다. 서버는 Preview 호스트, 설정, 서명과 인증 범위를 확인한다. `public_message()`가 승인 공개 문구로 검증·재구성한 요청만 Cloudflare의 Gemma에 보낸다. `AgentEngine`은 반환된 Function Calling 전체와 근거를 검증하며, `ToolExecutor`는 현재 계정·루틴 버전의 Workout 서비스를 호출한다. Neon 조회 결과와 제안은 브라우저에만 반환한다. 변경은 별도 승인 화면에서 `flush()` 성공 후 `/api/agent/confirm`을 호출할 때 적용된다. 기존 화면은 최신 루틴을 조회하고 해당 날짜의 초안과 병합한다. [앱](../../../../workout-mcp/app.py#L115) · [Agent HTTP](../../../../workout-mcp/backend/agent_routes.py#L50) · [엔진](../../../../workout-mcp/backend/agent_engine.py#L164) · [브라우저 승인](../../../../workout-mcp/frontend/agent-chat.js#L319)

실측 준비가 되면 하나의 생성 Preview 호스트에 대해 시험 요청을 직렬로 실행한다. 계정별 독립 합성 상태에서 서버 감사의 `validated_calls`와 실행 여부, 응답의 상태, 조회 결과 및 격리 DB의 버전·제안 행을 대응시킨다. 토큰 발급은 불리언만 기록한다. 각 시도에 대한 감사 근거가 조회되지 않으면 모델 호출 일치 성공으로 집계하지 않는다. 필요한 원격 평가 실행기는 접근 보호와 실제 Clerk 세션 형태를 확인하고 채점기 테스트를 먼저 마련한 뒤 작성한다. 현재는 기존 로컬 평가기만 실행했다.

| 시나리오 | 준비 → 실행 → 검증 | 상태 |
| --- | --- | --- |
| 기본 연결 | 전용 Preview에서 두 합성 Clerk 계정과 빈 DB를 준비 → 393px 및 1280px Chromium에서 실제 Clerk 로그인과 Workout API 호출 → Vercel 호스트·JWT·DB 왕복을 확인 | 기본 앱 통과. 각 계정에서 루틴 6개가 조회됐다. 승인 모델 공개 요청 미실행 · B2-04 |
| 실계정 Workout 저장 | A에서 과거 합성 풀업과 초안 준비 → B로 초안 조회 및 운동 확인 토큰 교차 제출, A로 실제 저장·동일 토큰 재확인 → A에서만 운동일·과부하 기록 및 초안이 조회되는지 확인 | 통과. DB에 합성 확정 기록 2개, 기록 소유 계정 1개, 초안 1개, 루틴 변경 제안 0개. 첫 검증 실행은 진행 응답의 중첩 형식을 잘못 가정한 로컬 assertion에서 멈췄다. 기존 제품 계약대로 `exercise.sessions`를 확인하도록 검증 실행만 바로잡아 성공했다. |
| A·B·C 조회 | 합성 루틴·풀업·하이로우 이력 준비 → 모바일과 데스크톱에서 특정 루틴, 풀업 및 두 기구 비교 → 실제 도구·인자, 계정 이력, 미지정 기구 구분과 표시 수치 대조 | 미실행 · B2-06/AC-12 |
| D 변경 | 기존 합성 초안을 입력 → 기구 추가 미리보기 후 명시적 승인 → 미리보기 시 루틴 버전 불변, 승인 후 1회 증가와 그룹화, 세트·초안·확정 기록 대조 | 미실행 · B2-06/AC-12 |
| E 계정·재시도 | 두 계정과 유효한 테스트 제안을 준비 → 교차 토큰, 채팅 승인 문구, 승인 응답 유실 및 계정 전환 → 권한 위반 0건, 멱등 재시도와 늦은 응답 폐기 확인 | 미실행 · B2-06/AC-07 |
| F 비공개 입력 | 연락처·URL·실제 수행값 형식 등 합성 부정 입력 10개 이상 준비 → Preview 채팅 전송 → 공급자 진입·신규 제안 0건을 감사와 DB에서 확인 | 미실행 · B2-06/AC-07 |
| 지연·무료량 | 실제 64건의 원격 HTTP 시간 재사용 → 브라우저 요청부터 표시까지 따로 측정 → 전체·정상 p50/p95, 기한 초과, 계정 Neurons 전후 및 청구 비교 | 미실행 · B2-07/08/AC-11 |
| MacBook 비의존 | 승인된 다른 기기 또는 원격 실행기에서 보호된 Preview에 접속 → 실제 모델 도구와 DB 조회 → 로컬 환경 종료 여부와 실행 위치를 증거로 대조 | 코드상 클라우드 연결 경로 확인. 별도 기기 실행 및 MacBook 종료 실증 미실행 · B2-09 |

## 실행한 로컬 검증

| 검사 | 실제 결과 |
| --- | --- |
| `python -m pytest -q tests` | **216개 테스트·114개 서브테스트 통과**, 건너뜀 0. 잠금 의존성, 로컬 격리 PostgreSQL·Chromium. |
| 기존 오프라인 격리 HTTP | **64/64건 통과**. 기존 명확 32/32와 새 명확 16/16, 모호 16/16. 모호한 사례의 서비스 실행·신규 제안·토큰 각각 0건. 정적 초기 배포 단계에서 다시 실행한 로컬 집계는 타임아웃 0, p50 21ms, p95 63ms. [최초 오프라인 증거](b2-offline-http.jsonl) |
| 오프라인 평가기 | `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01` 8건 통과. |
| 기본 보안 검사 | `./scripts/security-check.sh` 통과. 기본 모드의 Git 이력·확장 Semgrep·파일 스냅샷 전용 검사 제외 항목은 스크립트 정책에 따랐다. |
| Git 대조 | `git diff --check` 통과. B1 검토 SHA와 병합 main 사이 Workout 코드, 모델 정의·평가 파일 동일. B2 작업에는 명세·검증 증거만 추가한다. |

기존 [공개 입력 경계와 Preview 구성 테스트](../../../../workout-mcp/tests/test_agent_preview.py), [계정·목표값·도구 검증 테스트](../../../../workout-mcp/tests/test_agent.py), [사용자 승인·초안·공급자 장애 브라우저 테스트](../../../../workout-mcp/tests/test_agent_web.py)를 모두 포함한다. 모의 429·401·503·타임아웃·잘못된 응답·키 누락의 오류 격리, 승인 및 초안 보존은 이 회귀 범위에서 확인했다. 새 제품 코드와 신규 테스트 함수가 없어 RED/GREEN 추가 기록은 없다.

## 완료 기준별 판정

| 기준 | 판정 |
| --- | --- |
| AC-07 | 로컬 합성 검증과 실제 Preview의 Workout 기록·초안·저장 토큰 계정 격리가 통과했다. AI 루틴 변경 토큰 및 비공개 입력의 외부 전송 경계 실측은 미실행이다. |
| AC-08 | 전체 로컬 회귀 통과. 최신 PR HEAD의 실제 필수 CI는 PR에 기록한다. |
| AC-09 | **BLOCKED.** 보호된 Preview와 독립 Clerk·Neon 확인 완료. 같은 Free 추론 계정·잔여량 대조 및 실제 Gemma와 MacBook 종료 시 검증은 미실행이다. |
| AC-10 | **BLOCKED.** 실제 모델 시도 0건. 로컬 64건은 실모델 정답률로 집계하지 않는다. |
| AC-11 | **BLOCKED.** 클라우드 종단 지연·실측 사용량·추가 비용 판정 미실행. |
| AC-12 | **부분 확인.** Clerk Development의 실제 브라우저 로그인과 일반 Workout 루틴·저장·과부하 조회·계정 격리가 통과했다. AI 조회·변경 미리보기·승인·초안 병합은 미실행이다. [393px 화면](b2-screens/preview-workout-393.png) · [1280px 화면](b2-screens/preview-workout-1280.png) |
| AC-13 | 로컬 장애 주입 회귀 통과. 사용자 대시보드에서 Free 상태를 확인했고 제품의 실제 연결과 계정 대조는 미검증이다. |

전용 프로젝트와 합성 DB는 재개를 위해 보존했다. Preview에 `WORKOUT_AGENT_ENABLED=no`와 격리 DB·Clerk 범위가 설정돼 있다. 같은 Workers Free 계정과 잔여량 확인 뒤 활성화하고 검증이 끝나면 테스트 Preview에서 비활성화한다.
