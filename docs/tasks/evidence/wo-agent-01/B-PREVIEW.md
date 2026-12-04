# WO-AGENT-01 B · 연결 구현과 검증 상태

| 기준 | SHA 또는 상태 |
| --- | --- |
| 기준 main | `6a6fc9941e4818c79c839f84356e37179d12851c` |
| 승인 명세 | `52568ea0bd22a7564e62f67c0e04317ef797a3c1` |
| A2 선행 검토 HEAD | `616b411b61c5f6d671d48288bdf0454b79a476d8` |
| 최종 검토 HEAD 및 CI | PR 본문에 기록한다. 해당 SHA에서 이 파일을 열면 아래 코드 링크도 같은 트리에 연결된다. |
| B 상태 | **실제 Preview 검증 차단.** 구현과 합성·오프라인 검증은 완료했다. |

## 연결 방식

Vercel 표준 Preview, 명시적 live 모드와 기능 플래그, 생성 도메인, 고정 모델을 검사한다. 격리 DB와 Clerk로 구성된 앱만 기존 Cloudflare Provider를 사용한다. 합성 Provider 주입 경로와 v1 응답 형식은 그대로 사용한다. 브라우저는 서버가 제공한 모드로 안내를 표시한다.

```mermaid
flowchart LR
    Browser["Workout 브라우저"] -->|"Clerk Bearer와 채팅 입력"| API["Vercel Preview Agent API"]
    API -->|"공개 문장 및 고정 도구 정의"| Model["Workers AI Free · Gemma"]
    Model -->|"도구 이름과 공개 인자"| API
    API -->|"검증된 조회 또는 변경 제안"| Workout["기존 Workout 서비스"]
    Workout -->|"계정별 조회와 트랜잭션"| SQL["격리 PostgreSQL"]
    Workout -->|"조회 결과 또는 미리보기"| Browser
    Browser -->|"사용자 승인 버튼과 토큰"| API
```

| 파일 | 역할 |
| --- | --- |
| [app.py](../../../../workout-mcp/app.py#L113) · [agent_preview.py](../../../../workout-mcp/backend/agent_preview.py#L9) | Vercel Preview 조건, 실제 요청 호스트와 승인 모델을 검사한다. 격리 DB·Clerk 설정 누락 시 일반 DB에 연결하지 않는다. 격리 설정이 있고 추론 설정만 잘못되면 기존 운동 앱만 제공한다. |
| [agent_provider.py](../../../../workout-mcp/backend/agent_provider.py#L99) | 기존 고정 모델·도구·REST 설정을 사용한다. Vercel 호출마다 전용 HTTP 클라이언트를 열고 닫는다. 환경 프록시와 리디렉션을 끄고 외부 요청은 한 번만 보낸다. |
| [agent_public.py](../../../../workout-mcp/backend/agent_public.py#L102) · [agent_engine.py](../../../../workout-mcp/backend/agent_engine.py#L150) | 입력 전체를 고정 공개 예문이나 목표 변경 문형으로 대조한다. 승인된 공개 어휘와 범위 안의 목표로 문장을 재조립하고, 모델 선택은 기존 스키마·동작 근거 검사로 검증한다. |
| [agent_routes.py](../../../../workout-mcp/backend/agent_routes.py#L50) | 성공·실패 DTO와 인증·승인 계약을 유지하면서 Preview 평가에 필요한 시간, 검증된 호출, 실행기 진입, 제안 발급 여부를 계측한다. 실행기 진입은 정상 서비스 완료 표시와 다르다. |
| [web.py](../../../../workout-mcp/backend/web.py#L77) · [agent-chat.js](../../../../workout-mcp/frontend/agent-chat.js#L61) | 합성 표시와 Gemma 모드, 공개 입력 안내를 구분한다. 기존 세션 세대, 승인 버튼, 초안 저장 및 병합을 사용한다. |

HTTP 클라이언트를 호출마다 닫는 설계를 선택했다. Vercel이 다른 이벤트 루프에서 종료된 연결을 재사용할 가능성을 피하며, 새로운 TLS 연결 비용은 Preview에서 측정해야 한다. 같은 앱 객체를 서로 다른 이벤트 루프로 호출하는 테스트를 추가했다. 모든 성공과 오류에서 실제 운동 서비스 호출이나 토큰 발급은 A1의 검증 경계를 통과해야 한다.

공백과 제한된 동의어·조사 변형은 고정 공개 예문으로 바뀐다. 예를 들어 “PULL B 루틴을 보여 줘.”는 PULL B 종목 조회용 공개 문장으로 재구성한다. 카탈로그를 벗어난 이름·수치나 실제 수행값은 보내지 않는다. 목표 변경의 경우에만 “PULL B의 하이로우 목표를 4세트, 8~11회, 휴식 120초로 바꿔 줘.” 같은 한정된 문형에서 기존 숫자 범위를 검사한다. 연락처·메모 등을 덧붙이면 문장 전체를 거부한다. 임의 문장 정규화와 동적 사용자 데이터 전송을 하지 않도록 제한한 결과 자유로운 한국어 표현의 범위는 좁다. DB 기록과 사용자 계정·토큰은 모델의 입력이나 결과 로그에 포함되지 않는다.

## Free 플랜과 Preview의 확인 상태

- Cloudflare 공식 문서는 Gemma 4가 Workers Free 제공 모형이며 Function Calling과 호환 REST를 지원한다고 안내한다. Free 한도는 하루 10,000 Neurons이고 UTC 자정에 초기화된다. Free 한도를 넘기면 오류로 차단되고 Paid 상태에서는 초과분이 청구될 수 있다. [Free 모델](https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/) · [모형](https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/) · [호환 REST](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/) · [가격](https://developers.cloudflare.com/workers-ai/platform/pricing/) · [한도](https://developers.cloudflare.com/workers-ai/platform/limits/)
- Cloudflare의 일반·서비스 약관과 모델 라이선스가 적용된다. 확인한 조건에서 개인 합성 검증을 금지하는 조항은 찾지 못했다. 비상태 추론 입력·출력은 기본적으로 필요한 처리 동안 보관되며, 보안·법적 예외와 운영 메타데이터가 있다. 이번 연결은 직접 추론 경로와 공개 입력으로 제한한다. [약관](https://www.cloudflare.com/terms/) · [서비스별 조건](https://www.cloudflare.com/service-specific-terms-overview/) · [데이터 정책](https://developers.cloudflare.com/workers-ai/platform/data-usage/)
- 기존 로컬 토큰의 활성 상태는 검증 API에서 HTTP 200으로 확인했다. 동일 토큰의 계정 구독 조회는 HTTP 403이었다. Cloudflare 대시보드 브라우저 호스트에도 접근할 수 없어 **현재 Free 상태·잔여 Neurons·유료 경로 미사용을 확인하지 못했다**. 추론은 0회이며 플랜 변경이나 결제수단 추가도 없었다.
- 인증된 Vercel·Neon 목록에서 확인한 Workout 자원은 기존 운영 대상이었다. 별도 Preview 프로젝트, 운영 기록이 없는 격리 DB와 Clerk 테스트 인스턴스의 이용 가능한 설정은 확인되지 않았다. 캐시된 CLI는 있었으나 인증은 확인되지 않았고 서비스 목록은 기존 연결 도구에서 읽었다. 세부 재사용 여부와 비용은 [B2 준비 조사](B2-READINESS.md)에 기록했다. 배포 ID와 Preview URL은 없다. Vercel Hobby는 개인·비상업용이며 Preview 접근에는 배포 보호와 앱 인증을 각각 확인한다. [Vercel 환경](https://vercel.com/docs/deployments/environments) · [Hobby](https://vercel.com/docs/plans/hobby) · [배포 보호](https://vercel.com/docs/deployment-protection)

## 새 테스트와 검증 과정

기능 변경 전 실행은 17건 실패·9건 통과였다. 기준 코드에 공개 문구 재구성 및 활성 Preview 공급자 조립이 없고 격리 설정을 확인하지 않아 실패했다. 운영 기본 차단에 해당하는 9건은 기준에서도 통과했다. 추가 공급자 장애 사례와 브라우저 모드 검증은 뒤이어 추가했다.

| 테스트 · 종류 | 사전 조건과 입력 | 검증 방법·기대 결과 | 실제 결과 · 기준 |
| --- | --- | --- | --- |
| [고정 문장과 공개 목표 재구성](../../../../workout-mcp/tests/test_agent_preview.py#L30) · 단위 | 고정 64건, 띄어쓰기·명시적 동의어, 검증 범위 내 목표 | 전체 corpus 순서와 값 대조, 공개 변형의 정확한 재구성 | RED → GREEN · B-02 / AC-07 |
| [비공개 입력 거부](../../../../workout-mcp/tests/test_agent_preview.py#L56) · 단위 | 이메일·전화·URL·메모·실측·날짜·사용자 루틴·주입 문장과 잘못된 목표 | 입력 전체에서 전송 문장 미생성 | RED → GREEN 12건 · B-02 / AC-07 |
| [비활성 및 잘못된 구성](../../../../workout-mcp/tests/test_agent_preview.py#L128) · HTTP 회귀 | 플래그, Preview·운영 표시, 호스트, 모형, API 키와 계정 ID | 채팅 숨김·서버 차단·no-store·모델 호출 0. 운동 조회와 MCP 인증 메타데이터 정상 | GREEN 10건 · B-01·05 / AC-08·13 |
| [격리 자원 누락과 폴백 차단](../../../../workout-mcp/tests/test_agent_preview.py#L149) · HTTP 통합 | Preview DB 또는 Clerk를 빼고 기존 환경을 유지 | 503과 no-store, 일반 PostgreSQL 저장소 생성 0 | RED → GREEN 2건 · B-01 / AC-07 |
| [제품 요청의 외부 전송](../../../../workout-mcp/tests/test_agent_preview.py#L164) · HTTP 통합 | 전용 DSN·테스트 Clerk·가짜 공급자 토큰. 비공개 문장과 정상 공개 표현 | 첫 입력 외부 전송 0. 둘째 헤더·본문·공식 URL을 캡처하고 v1 결과와 로그 민감정보 부재 검사 | RED → GREEN · B-01·02·03 / AC-07·08 |
| [서로 다른 이벤트 루프와 리디렉션](../../../../workout-mcp/tests/test_agent_preview.py#L203) · 통합 | 동일 앱을 두 이벤트 루프로 요청하고 307 주입 | 클라이언트 2개 모두 종료, 각 1회만 공식 주소, 프록시 비활성 및 5초·8초 정책 | RED → GREEN · B-03 / AC-07·13 |
| [공급자 장애와 운동 서비스 독립성](../../../../workout-mcp/tests/test_agent_preview.py#L238) · HTTP 회귀 | 무료/일시 429, 401, 503, 타임아웃과 구조 오류 | 상태·no-store, 호출 1회·종료, 실행기·토큰 0, 기존 Workout 정상 | GREEN 6건 · B-03·05 / AC-08·13 |
| [채팅 승인 오분류 차단](../../../../workout-mcp/tests/test_agent_preview.py#L263) · HTTP 회귀 | 승인 문장에 테스트 더블이 open_workout 반환 | 모델 오선택만 계측되고 실제 요청은 추가 확인. 실행기·토큰 0 | GREEN · B-04 / AC-07 |
| [모드 표시와 지원 범위](../../../../workout-mcp/tests/test_agent_web.py#L780) · Chromium | Gemma 표시 모드 및 모의 HTTP. 정상 조회와 비공개 입력 | 모드 예문, 조회 결과, 공개 문구 안내 DOM 확인 | GREEN · B-05 / AC-08. 실모델 AC-12 미실행 |

**Arrange → Act → Assert.** 별도 합성 PostgreSQL과 가짜 세션을 설정하고 HTTP MockTransport로 공급자 요청을 캡처한다. 비공개 입력과 허용 변형을 같은 제품 API에 보낸다. 전자는 외부 호출 0건이고 후자는 전용 인증, 공식 주소, 고정 설정과 서버 문장만 포함하는 1건인지 확인한다.

**Arrange → Act → Assert.** 같은 앱과 리디렉션을 반환하는 전송 더블을 준비한다. 두 이벤트 루프에서 각각 실행한다. 응답은 공급자 오류이며 요청은 2건 모두 공식 호스트로만 향했는지, 클라이언트가 각각 종료됐는지 검사한다.

## 검증 결과와 B 재개 조건

| 검증 | 실제 결과 |
| --- | --- |
| RED → GREEN | 기준 17건 실패·9건 통과. Preview 별칭에서의 차단을 추가로 RED에서 확인했다. 최종 신규 테스트 36건 통과. |
| Workout 전체 | 격리 PostgreSQL과 Chromium에서 206개 테스트·107개 서브테스트 통과. A1의 P1-01/P1-02, A2 승인·초안·계정 전환 회귀 포함. |
| 고정 64건 오프라인 격리 HTTP | 전체 64/64, 기존 명확 32/32, 새 명확 16/16, 모호한 16건의 서비스·제안·토큰 0건. 로컬 왕복 p50 15ms, p95 40ms, 타임아웃 0건. [정제 결과](b-offline-http.jsonl) |
| 헤더·본문·화면 | 테스트 더블에서 외부 전송 경계를 캡처하고 Chromium에서 실제 연결 모드용 안내를 검증했다. 이 스크린샷의 응답은 모의 공급자 결과다. [합성 화면](b-preview-label-mock.png) |
| 오프라인 평가기, 보안, diff | 평가기 8개, 기본 보안 검사, 커밋 범위 Gitleaks 및 diff 통과. 기본 검사 밖 확장 스캔은 미실행. 처음에는 합성 테스트 호스트 리터럴을 개인정보 검사기가 운영 호스트 패턴으로 검출했다. 가짜 호스트가 생성되는 fixture로 명시해 수정했다. |
| 실제 Preview 배포 및 Gemma 평가 | **차단.** 요청 0건. 정확도 29/32, 44/48과 Preview 앱 정상 p95 8초를 판정할 수 없다. 무료 사용량 전후 차이, 냉·온 실행, 실제 브라우저 승인 흐름과 클라우드 독립 실행도 미검증. |
| 최종 GitHub Actions | PR의 최종 HEAD 및 두 결과 링크를 확인한다. |

공급자의 모델·시스템 문구·도구 정의, 64개 평가 문장과 예상 인자, 기존 P1 보안 회귀를 비교했다. 이번 변경의 계정 검증 API 응답은 추론 성공률이나 과금 확인의 증거가 아니다. B 단계의 로컬 계약 검증은 AC-07·08 및 AC-13의 장애 회귀를 뒷받침한다. AC-09~12와 AC-13의 실제 Free 계정 조건은 별도 증거가 필요하다.

실측을 재개하려면 읽기 전용 계정 화면에서 Workers Free·유료 경로 비활성·당일 잔여량을 확인하고, 비어 있는 합성 DB와 독립 Clerk를 연결한 보호된 Preview를 지정한다. 검증한 워크트리의 SHA를 Preview ID·소스와 대조한다. 고정 64건과 부정 사례를 한 번씩 실행하고 실제 호출·응답·DB 상태, 전체/정상 p50·p95와 사용량 차이를 분리한다. 브라우저에서는 조회·비교·기구 추가·승인·초안 보존을 실제로 확인한다. 코드상 Vercel에서 Cloudflare와 PostgreSQL에 직접 연결하지만 MacBook이 꺼진 상태의 실증은 미실행이다.
