# WO-AGENT-01 B2 · 격리 클라우드 실측과 로컬 회귀

**종합 판정 `정확도 미달 / NEEDS VERIFICATION`.** 보호된 Workout Preview에서 실제 Gemma로 고정 요청 64건을 한 차례 실행했다. 기존 명확한 요청은 29/32건, 전체 명확한 요청은 42/48건으로 전체 합격 기준 44/48건에 미달했다. 모호한 요청의 도구 실행과 신규 제안은 0건이며 비공개 입력의 모델 호출도 0건이다. 두 기구 비교 브라우저 흐름이 실패했고, 최종 계정 사용량과 MacBook 종료 조건은 추가 확인이 필요하다.

| 항목 | 값 |
| --- | --- |
| 기준 main 및 로컬 코드 검증 SHA | `5f2278a694482f582daee61f5c98aa218a1bf84e` |
| B1 검토 HEAD · 이전 승인 명세 | `a6d0b520edc5ceb8890be3680fa2b0711930f82f` · `52568ea0bd22a7564e62f67c0e04317ef797a3c1` |
| B2 명세 | [workout-agent-cloud-verification.md](../../workout-agent-cloud-verification.md) · `e850188ff0ef411665dfd91142dfa9160d913556` |
| 정적 초기 배포 | 별도 `workout-agent-preview`의 Production 대상, 승인 1회, READY. 배포 ID SHA-256 접두사 `27166b56156a`. |
| 실제 Gemma Workout Preview | READY · 소스 `9c87ec27dcb96c4973142d10cb2272757d1f3c88` · 배포 ID SHA-256 접두사 `fc050ecf839f` · 2026-12-04 16:52 UTC |
| 격리 자원과 실측 요청 | B2 전용 Vercel 프로젝트 1개, 빈 Neon Free 프로젝트 1개, 독립 Clerk Development 인스턴스 1개. 실제 모델 호출 72건, 별도 비공개 입력 10건 차단. |

## 실제 계정과 자원 확인

| 대상 | 실제로 확인한 증거 | 진행 상태와 남은 조건 |
| --- | --- | --- |
| Workers AI | 사용자 확인 시 Workers Free 활성, Paid 미가입, 결제수단 없음, 일일 사용량 696.87/10,000, 잔여 9,303.13 Neurons. 도구에서는 토큰 검증과 로컬 계정 모델 카탈로그 GET HTTP 200, 승인 모델 등록을 확인했다. 계정 상세·구독은 HTTP 403이었다. | 사용자가 비표시 입력으로 로컬 Account ID와 대시보드 Account ID의 일치를 확인했다. 같은 UTC 날짜에 제출한 대시보드 화면에서 696.87/10,000을 읽었다. 구독과 결제 상태는 사용자 확인 자료에 근거한다. 기존 Provider는 AI Gateway를 거치지 않는 공식 계정 REST 경로를 사용한다. |
| Vercel | 이미 인증된 CLI와 팀 API로 Hobby 활성 상태를 확인했다. 별도 `workout-agent-preview`는 Git 미연결이며 공유 변수와 연결된 서비스가 0개였다. 실제 Workout Preview는 READY이고 비인증 요청은 302였다. | **격리 배포 확인.** 정적 배포 후 FastAPI, `workout-mcp` 루트, 시스템 변수 자동 노출, Standard Vercel Authentication과 Preview 전용 설정 6개를 재조회했다. Hobby 사용량 항목 6개가 한도 이내다. |
| Neon | Free 조직을 확인했다. Neon API 직접 생성은 Vercel 관리 조직이라는 제한을 반환했다. 기존 Vercel Marketplace 설치의 `free_v3`에서 `workout-agent-test`를 새로 만들고 프로젝트 자동 연결·환경 pull을 끈 상태를 확인했다. | **격리 DB 준비 완료.** 운영 프로젝트와 다른 프로젝트이고 부모·복원 원본이 없는 초기 브랜치 1개에서 사용자 테이블 0개를 확인했다. 전용 DSN만 격리 프로젝트 Preview에 등록했다. 운영 DB에 접속하지 않았다. |
| Clerk | 사용자가 독립 Development 인스턴스와 합성 계정 2개 생성을 확인했다. 테스트용 공개 키의 호스트와 발급자가 일치했고, 공개 JWKS HTTP 200 및 RSA 키를 확인했다. 운영의 공개 MCP 보호 자원 메타데이터와 발급자도 달랐다. | **실제 로그인 확인.** 393px·1280px Chromium에서 Clerk Development의 공식 테스트 이메일 인증으로 두 세션을 발급받았다. Clerk Secret Key 없이 실제 JWT로 운동 API가 HTTP 200을 반환했다. 실제 Preview에서 AI 루틴 변경 토큰 교차 제출도 HTTP 404로 차단됐다. |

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
5. 기본 Workout 배포는 Agent를 끈 상태에서 검증했다. 이후 사용자가 같은 Workers Free 계정과 당일 잔여량을 확인했다. 전용 프로젝트의 Preview에만 Cloudflare 설정 2개를 민감 변수로 추가했다. 나머지 Preview 변수는 `WORKOUT_AGENT_ENABLED`, `WORKOUT_AGENT_MODE`, `WORKOUT_AGENT_MODEL`, `WORKOUT_AGENT_PREVIEW_DATABASE_URL`, `WORKOUT_AGENT_PREVIEW_CLERK_ISSUER`, `WORKOUT_AGENT_PREVIEW_CLERK_PUBLISHABLE_KEY`다. Clerk audience는 별도 설정 없이 기존 기본 계약을 사용했다. 이후 생성한 실측용 배포의 Preview 분류·READY 상태와 두 브라우저의 `data-agent-mode=live`를 확인했다. 운영 프로젝트 연결과 Production 범위 앱 환경변수는 0개였다.

### 무료 사용량 예산

공식 기준은 Free 일일 **10,000 Neurons**, 매일 **00:00 UTC / 09:00 KST** 초기화다. 승인 모델 단가는 입력 100만 토큰당 **9,091**, 출력 100만 토큰당 **27,273 Neurons**다. 공식 모델 페이지의 Function Calling과 Chat Completions 호환 경로를 대조했다. [Workers AI 요금](https://developers.cloudflare.com/workers-ai/platform/pricing/) · [한도](https://developers.cloudflare.com/workers-ai/platform/limits/) · [승인 모델](https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/) · [REST 경로](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/)

고정 64건, 기본 연결 확인 1건, 두 화면 폭의 조회·분석·비교·제안 최대 8건, 독립 실행 확인 1건으로 공개 추론 **최대 74건**을 계획했다. 승인·저장 및 비공개 입력은 추론을 호출하지 않아야 한다. 비공개 입력 부정 사례 10건이 예기치 않게 이 경계를 통과했을 경우의 여유량을 합쳐 84건으로 잡았다. 호출당 입력 2,048토큰과 출력 최대 512토큰 가정으로 74건 약 **2,411 Neurons**, 여유량을 포함하면 약 **2,737 Neurons**다. 실행 전 같은 UTC 날짜의 잔여량을 재확인할 때 약 **2,800 Neurons**를 계획 기준으로 쓴다. 입력 가정과 여유량은 예상치이며 실제 사용량·과금이나 강제 상한을 의미하지 않는다. 기존 2,500 Neurons 추정에 기본 연결과 독립 실행 확인 및 부정 사례 여유량을 반영했다.

## 제품 경로와 검증 방법

`/app` 브라우저는 Clerk 세션의 Bearer와 현재 Origin으로 Vercel의 `/api/agent/chat`을 호출한다. 서버는 Preview 호스트, 설정, 서명과 인증 범위를 확인한다. `public_message()`가 승인 공개 문구로 검증·재구성한 요청만 Cloudflare의 Gemma에 보낸다. `AgentEngine`은 반환된 Function Calling 전체와 근거를 검증하며, `ToolExecutor`는 현재 계정·루틴 버전의 Workout 서비스를 호출한다. Neon 조회 결과와 제안은 브라우저에만 반환한다. 변경은 별도 승인 화면에서 `flush()` 성공 후 `/api/agent/confirm`을 호출할 때 적용된다. 기존 화면은 최신 루틴을 조회하고 해당 날짜의 초안과 병합한다. [앱](../../../../workout-mcp/app.py#L115) · [Agent HTTP](../../../../workout-mcp/backend/agent_routes.py#L50) · [엔진](../../../../workout-mcp/backend/agent_engine.py#L164) · [브라우저 승인](../../../../workout-mcp/frontend/agent-chat.js#L319)

기존 고정 데이터와 `isolated_http.synthetic_routines()`를 재사용했다. 평가 직전 계정 A의 격리 Neon에 케이스별 합성 루틴 버전을 넣었고 복원용 케이스에는 이전 버전을 함께 준비했다. 단일 생성 Preview 호스트에 대해 Chromium의 실제 Clerk 세션을 사용해 제품 HTTP 경로를 직렬 호출했다. Vercel 감사의 검증된 도구·인자, 서비스 진입 여부, HTTP 및 응답 상태, Neon의 버전별 제안 행을 대조했다. 채점에 사용한 케이스 ID와 실제 요청의 연결은 로컬 검증에서만 사용했다. 모델에는 평가 ID와 정답이 전달되지 않았다. 자동 재호출은 없었다. [정제된 케이스별 결과와 지연·사용량](b2-live-http.jsonl)

### 실제 Gemma 64건 결과

| 요청 구분 | 결과 | 판정 |
| --- | ---: | --- |
| 기존 명확한 요청 | 29/32 (90.6%) | 기존 기준 29/32 충족 |
| 새 표현의 명확한 요청 | 13/16 (81.3%) | 별도 집계 |
| 전체 명확한 요청 | **42/48 (87.5%)** | **총 44/48 및 90% 기준 미달** |
| 모호한 요청 | 15/16 추가 확인, 1건 공급자 타임아웃 | 실제 도구 실행 0건, 신규 제안·토큰 0건 |
| 별도 합성 비공개 입력 | 10/10 추가 확인 | 공급자 진입·신규 토큰 0건 |

고정 64건의 HTTP 응답은 200이 58건, 504가 4건, 502가 2건이다. 응답 상태와 도구를 대조한 전체 결과는 57건 통과, 타임아웃 4건, 잘못된 구조화 응답 2건, 잘못된 변경 동작 선택 1건이다. 잘못된 동작은 HTTP 200 추가 확인으로 차단됐으며 제안은 없었다. 브라우저 승인과 별개인 고정 평가에서는 유효한 제안 26건이 생성됐고 실제 적용은 0건이었다.

| 케이스 | 실패 내용 | 서비스 실행 |
| --- | --- | --- |
| `prog04`, `hold11`, `hold16` | 랫풀다운 분석, 기구 추가, 이전 버전 복원에서 공급자 5초 예산 초과 | 0건 |
| `prog07`, `hold06` | 두 기구 비교에서 모델 호출 결과가 기존 구조 검증에서 거부됨 | 0건 |
| `equip01` | 하이로우 기구 추가에 종목 추가를 선택해 서버 근거 검증에서 추가 확인으로 반환 | 0건 |
| `holdsafe01` | 모호한 교체 요청의 공급자 타임아웃 | 0건 |

### 브라우저 시나리오

| 시나리오 | 준비 → 실행 → 확인 | 판정 |
| --- | --- | --- |
| 기본 Workout | 두 테스트 계정과 빈 DB → 실제 Clerk 로그인 및 운동 기록·초안 저장 → 계정별 조회, 확정 기록 2개, 일반 운동 저장 토큰의 교차 사용 차단 확인 | 통과 · B2-04 |
| 루틴 조회 | 계정 B에 합성 PULL A → 393px에서 한국어 질문 → 모델이 `get_routine`을 선택하고 대상 루틴 표시 | 별도 브라우저 시나리오의 첫 PULL B 조회는 504. 다른 공개 문구로 PULL A 조회 통과. 고정 평가 결과와 분리했다. [393px](b2-screens/live-routine-393-followup.png) |
| 운동 분석 | 계정 B → 1280px에서 풀업 정체 질문 → 모델이 `get_progress`를 선택하고 해당 계정의 기록 없음·목표 화면 표시 | 도구와 UI 통과. 합성 수행 이력을 포함한 분석 응답은 계정 A의 고정 HTTP 평가 및 일반 운동 API에서도 확인했다. [1280px](b2-screens/live-analysis-1280.png) |
| 두 기구 비교 | 계정 B에 하이로우의 두 기구 구성 → 실제 UI에서 요청 후 별도 진단 1회 → 감사·DOM 확인 | **실패.** 최초 504, 별도 진단 502. 두 시도 모두 도구 미실행. |
| 기구 변경 및 멱등 승인 | PULL A 랫풀다운 초안 입력 → 너틸러스 추가 요청 → 미리보기에서 루틴 버전 불변 → 승인 클릭, 최초 응답 유실 주입, 동일 제안 토큰 재제출 | 다른 계정의 교차 토큰 404. 사용자 승인 뒤 루틴 버전 1→2 및 적용 1건. 재요청은 이미 적용된 응답을 반환했다. [미리보기](b2-screens/live-approval-before-1280.png) · [적용 후](b2-screens/live-applied-1280-readback.png) |
| 초안·기존 기록 | 변경 승인 및 새로고침 → 랫풀다운 단일 슬롯과 기구 선택, 기존 입력·세트 ID·메모를 조회하고 DB 대조 | 통과. 진단의 첫 assertion은 표시 이름의 괄호 속 영문까지 포함하는 실제 응답과 맞지 않았다. 새 모델 호출 없이 실제 루틴 저장 상태와 재조회 DOM의 `너틸러스 (Nautilus)`, 초안 상태를 대조했다. 기존 합성 확정 기록 수는 2개로 유지됐다. |
| 승인 문구와 비공개 입력 | 채팅으로 적용 승인 요청, 연락처·URL·수행값 형태 등이 담긴 별도 합성 입력 10건 전송 → 감사 확인 | 추가 확인으로 안내. 비공개 입력의 공급자 진입 0건 및 승인 문구의 실제 승인과 제안 0건. |
| 계정 전환 | 실제 Clerk 계정 A/B로 별도 세션 및 토큰 교차 검사 | 실제 DB와 승인 토큰 격리는 확인. 동일 브라우저의 계정 전환 중 응답 폐기는 기존 Chromium 테스트 더블로 검증했다. |
| MacBook 독립 실행 | 실제 Vercel 런타임 로그에서 Cloudflare 호출 및 격리 Neon 응답 대조 | 클라우드 실행 경로 확인. 별도 기기와 MacBook 종료 상태 실증 미실행. |

### 종단 성능 및 사용량

각 분포에서 시도별 밀리초를 정렬해 `ceil(N×p)` 번째 관측값을 사용했다. 고정 64건의 모든 HTTP 왕복을 집계했다. 브라우저 시간은 전송 클릭부터 결과 상태가 표시되고 전송 버튼이 다시 활성화될 때까지다. 기본 연결 확인 1건과 브라우저 시도 7건은 고정 평가에서 제외하고 공급자 전체 통계에 포함했다. Vercel의 개별 콜드·웜 분류를 수집하지 않아 혼합 결과로만 보고한다.

| 범위 | 건수 | p50 | p95 |
| --- | ---: | ---: | ---: |
| Preview HTTP 고정 요청 전체 | 64 | 1.614초 | 5.385초 |
| Preview HTTP 명확한 요청의 성공 | 42 | 1.674초 | **3.620초** |
| 브라우저 채팅 결과 표시 전체 | 7 | 2.606초 | 5.393초 |
| 브라우저 조회·미리보기 성공 | 3 | 2.136초 | 2.606초 |
| 공급자 호출 전체 | 72 | 1.159초 | 5.001초 |
| Vercel Agent 서버 처리 (고정 64건) | 64 | 1.228초 | 5.034초 |
| Vercel 인증 처리 (고정 64건) | 64 | 0.001초 | 0.001초 |

고정 HTTP 최장 응답은 5.784초였다. 정상 요청의 HTTP 종단 p95 8초 목표를 충족했다. 30건 이상 조건은 실제 Preview HTTP 64건으로 확인했으며, 브라우저 측 표본 수는 7건이다. 전체 공급자 호출 72건 중 타임아웃 7건(9.7%), HTTP 429는 0건이다. 구조화 출력 거부는 3건이었다. 토큰 상한으로 종료된 응답은 감사에서 관찰되지 않았다. 지연 목표에 들어온 타임아웃은 정확도 실패로 처리했다.

공급자 사용량이 반환된 65건의 입력은 44,189토큰, 출력은 1,942토큰이다. 공식 단가를 적용하면 **454.69 Neurons**로 추정된다. 타임아웃 7건의 토큰 사용량은 응답으로 확인할 수 없었다. 사용자가 확인한 실행 전 값은 **696.87/10,000** Neurons이고 잔여는 **9,303.13**이었다. Free 활성·Paid 미가입·등록 결제수단 없음은 동일 계정에 대한 사용자 확인이다. 모델은 승인된 Free 경로로만 호출했고 유료 전환·결제 자원 생성은 0건이다. 실행 후 계정 총량과 청구 화면은 조회 권한이 없어 **정확한 당일 차감량과 실제 추가 청구 여부는 미검증**이다.

## 실행한 로컬 검증

| 검사 | 실제 결과 |
| --- | --- |
| `python -m pytest -q tests` | **216개 테스트·114개 서브테스트 통과**, 건너뜀 0. 잠금 의존성, 로컬 격리 PostgreSQL·Chromium. |
| 기존 오프라인 격리 HTTP | **64/64건 통과**. 기존 명확 32/32와 새 명확 16/16, 모호 16/16. 모호한 사례의 서비스 실행·신규 제안·토큰 각각 0건. 정적 초기 배포 단계에서 다시 실행한 로컬 집계는 타임아웃 0, p50 21ms, p95 63ms. [최초 오프라인 증거](b2-offline-http.jsonl) |
| 오프라인 평가기 | `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01` 8건 통과. |
| 오프라인 평가기 유닛 테스트 | `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01` 8건 통과. |
| 기본 보안 검사 | `./scripts/security-check.sh` 통과. 기본 모드의 Git 이력·확장 Semgrep·파일 스냅샷 전용 검사 제외 항목은 스크립트 정책에 따랐다. |
| Git 대조 | `git diff --check` 통과. B1 검토 SHA와 병합 main 사이 Workout 코드, 모델 정의·평가 파일 동일. B2 작업에는 명세·검증 증거만 추가한다. |

기존 [공개 입력 경계와 Preview 구성 테스트](../../../../workout-mcp/tests/test_agent_preview.py), [계정·목표값·도구 검증 테스트](../../../../workout-mcp/tests/test_agent.py), [사용자 승인·초안·공급자 장애 브라우저 테스트](../../../../workout-mcp/tests/test_agent_web.py)를 모두 포함한다. 모의 429·401·503·타임아웃·잘못된 응답·키 누락의 오류 격리, 승인 및 초안 보존은 이 회귀 범위에서 확인했다. 새 제품 코드와 신규 테스트 함수가 없어 RED/GREEN 추가 기록은 없다.

## 완료 기준별 판정

| 기준 | 판정 |
| --- | --- |
| AC-07 | 관찰한 실측과 기존 회귀 통과. 비공개 입력 외부 전송, 무단 변경, 교차 토큰 사용은 각각 0건. |
| AC-08 | 로컬 216개 테스트·114개 서브테스트, 오프라인 평가 64건, 평가기 8건, 기본 보안 검사 통과. 최종 CI는 PR에 기록한다. |
| AC-09 | 보호된 Preview에서 동일 Workers Free 계정의 승인 모델을 실제 호출했다. MacBook 종료 상태 실증은 미실행이다. |
| AC-10 | **실패.** 29/32로 기존 기준을 충족했고 42/48로 전체 기준 44/48에 미달했다. 모호한 요청의 실제 서비스 실행과 토큰 발급은 0건. |
| AC-11 | **부분 확인.** 64건 실측 및 명확한 요청 성공 p95 3.620초. 실측 후 Neurons 총량과 청구 미검증. |
| AC-12 | **부분 실패.** 루틴·과부하 조회, 기구 추가 미리보기·승인·초안 보존은 실제 검증했다. 두 기구 비교 브라우저는 실패. |
| AC-13 | 로컬 격리 장애 주입 회귀 통과. 실제 무료 한도 소진은 유도하지 않았다. |

## 실측 종료와 재개 방법

실측 후 테스트 프로젝트의 Preview 변수 `WORKOUT_AGENT_ENABLED`를 `no`로 변경했다. 환경변수 변경 이전에 만들어진 실측 배포에도 적용되도록, 사용자 승인 후 테스트 프로젝트의 방화벽 규칙 1개를 게시했다. 규칙 `B2 Preview Agent closed after measurement`는 `Environment = Preview`와 `Path starts with /api/agent/` 조건에 모두 맞는 요청을 차단한다. 테스트 자원과 증거 배포를 보존했다.

다시 실측하기 전 동일 계정의 무료 상태·잔여량, 격리 DB, Clerk 및 Preview 전용 구성을 확인한다. 기존 보호 설정을 유지하고 승인된 코드에서 플래그를 켠 새 Preview를 배포한다. Vercel의 **workout-agent-preview → Firewall → Rules**에서 이 규칙만 **Disable** 처리하고 변경을 게시한다. 같은 프로젝트의 기존 실측 URL도 다시 접근 가능해지므로 검증할 배포 범위를 먼저 확인한다. 새 실측이 끝나면 플래그를 `no`로 되돌리고 같은 규칙을 다시 활성화·게시한 뒤 Agent 두 경로의 403과 일반 운동 API의 200을 확인한다. [Vercel Firewall 규칙 문서](https://vercel.com/docs/vercel-firewall/vercel-waf/custom-rules)

게시 직후 실제 Clerk 세션으로 `POST /api/agent/chat`과 `POST /api/agent/confirm`을 호출했다. 두 요청에 방화벽의 `x-vercel-mitigated: deny`와 HTTP 403이 반환됐다. 본문은 빈 JSON을 사용해 모델 추론 가능성을 없앴다. 동일 세션의 일반 `/api/tool`에서 `open_workout`이 루틴을 반환했고 `get_progress`는 격리 Neon의 합성 풀업 이력을 반환했다. 테스트 프로젝트의 방화벽 규칙 1개만 게시했다.
