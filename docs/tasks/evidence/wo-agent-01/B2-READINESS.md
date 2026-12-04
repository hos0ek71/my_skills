# WO-AGENT-01 B2 · 격리 실측 환경의 읽기 전용 조사

B1은 Provider 연결 코드와 로컬 검증을 제출한다. B2의 자원 생성, 환경변수 설정, 배포 및 추론 요청은 별도 승인 범위다. 이번에는 연결된 서비스의 메타데이터, 현재 환경변수의 존재 여부와 기존 CLI 인증 상태만 조회했다.

## 재사용 가능 여부

| 서비스 | 확인한 내용 | 판단 및 추가 준비 |
| --- | --- | --- |
| Vercel | 연결 도구에서 Hobby 팀을 확인했다. 접근 가능한 Workout 프로젝트는 기존 운영 프로젝트 1개다. 최근 조회한 9개 배포는 모두 Production이었다. Preview 목록과 B 브랜치 배포는 0개다. 이름·범위만 조회한 Workout OAuth 및 DB 설정은 Production 스코프였다. 현재 GitHub 저장소가 연결된 Vercel 프로젝트는 확인되지 않았다. 캐시된 CLI 3개는 모두 `whoami` 인증 실패였다. | 인증된 연결 도구는 읽기에 재사용할 수 있다. 운영 프로젝트·인증·DB 구성은 실측 대상으로 사용하지 않는다. 격리 프로젝트를 지정하거나 승인 뒤 준비하고, 배포에 필요한 인증 및 Preview 보호를 확인한다. [Hobby](https://vercel.com/docs/plans/hobby) · [배포 보호](https://vercel.com/docs/deployment-protection) |
| Neon | 연결 도구에서 Free 조직과 프로젝트 1개를 확인했다. 기존 Workout DB에는 기본 `main` 브랜치만 있었고 별도 테스트 프로젝트나 브랜치는 확인되지 않았다. 로컬에 격리 Neon DSN이 없었다. 프로젝트·브랜치 메타데이터만 읽었다. | 계정 접근은 재사용할 수 있다. B2에는 빈 Free 프로젝트 또는 기존에 독립된 합성 프로젝트가 필요하다. 운영 데이터가 복제되는 일반 분기는 사용하지 않는다. [Neon 요금](https://neon.com/pricing) · [브랜치](https://neon.com/docs/introduction/branching) |
| Clerk | 운영 웹 설정에는 Clerk 발급자 설정이 있었으나 Preview 스코프의 별도 설정은 확인되지 않았다. 로컬 CLI·전용 설정·격리 발급자 변수 및 인증된 Clerk 조회 수단을 찾지 못했다. A2/B1의 합성 Clerk 픽스처는 로컬 테스트에만 쓰였다. | 기존 독립 Development 인스턴스의 존재 여부는 접근 불가다. 해당 인스턴스가 있다면 지정하고, 없다면 별도 Development 인스턴스와 합성 테스트 세션을 준비한다. Preview Origin에서 발급된 웹 Bearer와 MCP OAuth를 분리해 검증한다. [Clerk 개발 환경](https://clerk.com/docs/guides/development/managing-environments) · [합성 테스트 계정](https://clerk.com/docs/guides/development/testing/test-emails-and-phones) |
| Cloudflare 인증 | 이전 로컬 설정 파일이 있고 토큰 검증은 HTTP 200으로 활성 상태였다. 값은 공개하지 않았다. | 기존 자격증명은 사용 후보로 보존한다. 승인 뒤 같은 계정의 추론 범위를 확인하고 해당 계정의 Preview 서버 환경에만 연결한다. |
| Workers Free 및 잔여량 | 현재 추론 토큰으로 계정 구독 조회는 HTTP 403이었다. 브라우저 대시보드 연결도 접근 불가였다. 공식 Free 제공 정책은 확인했으나 해당 계정의 현재 플랜·유료 경로·잔여 Neurons는 확인하지 못했다. | 추론 토큰 권한을 넓히지 않고 별도 읽기 전용 계정 화면 또는 읽기 권한으로 Free 플랜, 당일 사용량, 유료 경로 미사용을 확인한다. [Cloudflare Billing 권한](https://developers.cloudflare.com/billing/understand/billing-permissions/) · [Workers AI 사용량](https://developers.cloudflare.com/workers-ai/platform/pricing/) |

## 승인 후 구성 순서

1. 실제 사용 계정의 Workers Free와 일일 잔여량을 먼저 읽기 전용으로 확인한다. UTC 자정 갱신 시각과 계정 내 다른 작업 여부를 기록한다.
2. 독립 Vercel Hobby 프로젝트의 Preview에서 테스트한다. 기존 운영 프로젝트 도메인과 DB 연결을 상속하지 않도록 하고, Vercel 인증 보호와 로그인 접근을 유지한다. 코드는 브랜치의 깨끗한 커밋에서 Preview로만 배포하고 커밋과 배포 ID를 대조한다.
3. 빈 Neon Free PostgreSQL에서 기존 앱의 초기화 경로로 스키마를 준비하고 합성 레코드만 넣는다. 같은 기간 별도 Clerk Development 인스턴스의 테스트 계정 두 개 이상으로 계정 간 격리와 승인 경계를 확인한다.
4. 생성된 Preview 호스트, 격리 발급자, DB, 필요 시 Clerk 공개 키·세션 audience를 [B 명세의 변수](../../workout-agent-live-preview.md#범위와-영향)에 맞춰 Preview 전용으로 설정한다. Cloudflare는 기존 추론 전용 자격증명으로만 연결한다. 확인 시에는 값이 아닌 변수 이름과 적용 스코프를 기록한다.
5. 고정 64건과 인증된 브라우저 시나리오를 분리해 실행한다. Preview·Cloudflare 측과 브라우저의 시간을 기록하고 현재 계정의 사용량 전후를 비교한다. 외부 실행기나 다른 기기를 쓸 수 있으면 Mac에 의존하지 않는 실제 요청을 추가로 확인한다.

## 예상 추가 비용

| 구성 | 현재 공개 요금 기준 예상 비용 |
| --- | --- |
| Vercel Hobby | 무료 사용량 안의 개인용 Preview 및 Vercel 인증을 사용하면 **$0**. 유료 비밀번호 보호, 업그레이드와 신규 도메인을 전제로 하지 않는다. [Hobby](https://vercel.com/docs/plans/hobby) |
| Neon Free | 새 빈 프로젝트가 Free 기준인 월 100 CU-hours, 1GB 저장 공간, 월 5GB 전송 이내면 **$0**. [Neon 요금과 한도](https://neon.com/pricing) |
| Clerk Hobby Development | 기본 개발 인스턴스와 합성 테스트 계정을 사용하면 **$0**. 개발 인스턴스 기본 사용자 한도는 100명이다. [Clerk 요금](https://clerk.com/pricing) · [개발 인스턴스 한도](https://clerk.com/docs/guides/development/managing-environments) |
| Cloudflare Workers Free | Free 계정 당일 잔여량 안에서 **$0**. 기존 격리 HTTP 실측은 사용량이 반환된 63건에서 약 442 Neurons로 추정됐다. 새 64건과 브라우저 8회 추론을 계획할 때 건당 입력 2,048·출력 512토큰을 가정하면 약 2,346 Neurons다. 2,500 Neurons는 계획용 여유량이며 실측값이나 강제 상한은 아니다. [P1-02 사용량](P1-02.md) · [Gemma 단가](https://developers.cloudflare.com/workers-ai/platform/pricing/) |

합계는 **무료 플랜 및 잔여 한도 확인을 전제로 추가 $0 예상**이다. 계정별 실제 잔여량과 청구금액은 확인되지 않았다. 이번 조사에서 새 클라우드 자원, 환경변수 변경, 배포 및 추론 요청은 0건이다.
