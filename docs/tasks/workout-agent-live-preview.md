# WO-AGENT-01 B · Gemma 실제 연결과 격리 Preview 검증

## 대상과 명세 확정

| 항목 | 값 |
| --- | --- |
| 작업 ID | WO-AGENT-01 B |
| 기준 main | `6a6fc9941e4818c79c839f84356e37179d12851c`, 시작 시 fetch 및 PR #13 병합 확인 |
| 선행 검토 | PR #11과 PR #13. A2 검토 HEAD `616b411b61c5f6d671d48288bdf0454b79a476d8` |
| 브랜치 | `dev/workout-agent-live-preview` |
| 승인 범위 | 사용자 요청의 B 구현, 로컬 격리 검증, 별도 PR. 실제 추론·배포는 Free 상태·잔여 사용량과 격리 Preview 자원을 확인한 경우에 진행한다. |
| 명세 SHA | 이 파일을 먼저 커밋하고 PR에 기록한다. |

## 목표와 근거

A2의 제품 앱 팩토리는 주입된 합성 Provider를 사용한다. B는 Vercel의 격리 Preview에서 승인 모델에 직접 연결한다. 같은 Agent v1 DTO, Clerk 검증, 운동 서비스와 초안 병합을 사용한다. 코드는 [A1](workout-gemini-agent-isolated-backend.md)과 [A2](workout-agent-web-ui.md), [상위 명세](workout-gemini-agent.md)의 AC-07~13 및 [초안](workout-draft-routine-sync.md)·[기구](workout-equipment-variants.md)·[마지막 운동](workout-routine-last-session.md)·[과부하 복원](workout-production-source-recovery.md) 계약을 따른다.

기준 SHA의 AGENTS, REQUIREMENTS, ARCHITECTURE, DECISIONS, REVIEW_POLICY, 작업 양식, 관련 Workout 명세와 README를 확인했다. B 대상 소스는 `app.py`, `backend/{agent_provider,agent_engine,agent_tools,agent_routes,web,neon_service,postgres_store}.py`, `frontend/{agent-chat,web-auth}.js`, `frontend/widget.html`, `vercel.json` 및 잠금 의존성이다. [사전 결과](evidence/wo-agent-01/RESULTS.md), [재평가](evidence/wo-agent-01/REEVALUATION.md), [A1](evidence/wo-agent-01/ISOLATED-BACKEND.md), [P1-01](evidence/wo-agent-01/P1-01.md), [P1-02](evidence/wo-agent-01/P1-02.md), [A2 증거](evidence/wo-agent-01/A2-WEB-UI.md)와 고정 평가를 기준으로 사용한다.

## 범위와 영향

- 공급자는 `@cf/google/gemma-4-26b-a4b-it` 하나다. 계정 단위 HTTPS Chat Completions, auto, 0, 비스트리밍, 512토큰, thinking 꺼짐, 요청당 1회, 공급자 5초·전체 8초, 기존 2개 조회 상한·응답 크기·검증을 유지한다. 실제 런타임에선 추론마다 TLS 검증을 사용하는 비동기 클라이언트를 열고 닫는다. 환경 프록시·리디렉션·자동 재시도·대체 모델·Gateway는 사용하지 않는다.
- `WORKOUT_AGENT_ENABLED=yes`와 `WORKOUT_AGENT_MODE=live-preview`, Vercel 시스템 `VERCEL=1`, `VERCEL_ENV=preview`, `VERCEL_TARGET_ENV=preview`를 함께 요구한다. 생성 `VERCEL_URL`의 `.vercel.app` HTTPS Origin으로만 검증한다. 적용 대상은 사전 확인한 별도 Preview 프로젝트다. Preview 모드에는 별도 `WORKOUT_AGENT_PREVIEW_DATABASE_URL` 및 `WORKOUT_AGENT_PREVIEW_CLERK_ISSUER`를 사용하고, 해당 모드에서 일반 DB와 Clerk 설정으로 폴백하지 않는다. 별도의 Clerk 공개 키와 세션 audience가 필요할 때는 각각 `WORKOUT_AGENT_PREVIEW_CLERK_PUBLISHABLE_KEY`, `WORKOUT_AGENT_PREVIEW_CLERK_AUDIENCE`를 쓴다. 기본 앱 경로는 기존 환경 계약을 유지한다.
- 추론용 `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`을 서버에서 검증한다. `WORKOUT_AGENT_MODEL`은 기본 승인 모델이며 다른 값은 구성 오류다. 확정한 격리 앱 설정이 정상일 때 Agent 설정만 누락되면 기존 Workout 앱은 계속 동작한다. 격리 DB 또는 Clerk 구성이 누락된 Preview는 연결 없이 설정 오류로 끝난다. 기본 비활성·운영 환경 차단·명시적 합성 주입을 검증한다.
- 공개 문구는 변경되지 않은 64개 공개 문장, 검토한 한정 별칭, 공개 루틴·종목과 제한값으로 재구성되는 명시적인 목표 변경 형식을 지원한다. 전체 문장을 대조하고 등록된 서버 문구 또는 서버 카탈로그와 범위가 확인된 목표 정수로만 새로 구성한다. 입력에 있는 숫자를 실제 기록에서 추측하거나, 일부를 잘라 전송하거나, 도구를 서버에서 선택하지 않는다. 양끝·연속 수평 공백을 처리하며 나머지 미등록 변형은 전송하지 않는다. 검증된 문구만 기존 근거·도구 검사를 거친다.
- UI는 Preview와 합성을 구분하고 외부 전송 범위와 지원 예시를 안내한다. 기존 초안·승인·토큰·계정 세대, DB 스키마, `/api/tool`·MCP 및 Agent v1 응답 본문을 유지한다. Preview 계측은 시간, 허용 스키마로 검증된 도구와 인자, 상태, 사용량 및 토큰 발급 여부를 기록한다. 사용자 문장 원문, 모델 원문, 인증정보, 운동 기록·응답, 사용자·계정 ID는 기록하지 않는다.
- 적용 요구사항은 [INV-01~06, WO-01~03, SE-01](../REQUIREMENTS.md), [DEC-04·06](../DECISIONS.md)이다. 운영 DB·환경·별칭·배포, 가격 변경, 자동 실호출 CI, 소스 이력 재작성, 별도 라우터 및 BACKLOG 항목은 제외한다.

### 공급자 및 Preview 사전 확인

Cloudflare는 승인 모델을 Workers Free에서 지원하며 Function Calling과 직접 호환 REST를 제공한다. 일일 10,000 Neurons를 UTC 자정에 초기화하고 Free에서 추가 계약 없이 한도를 초과한 호출을 거부한다. 표준 비상태 추론은 고객 입력·출력을 학습에 쓰지 않으며 보존은 운영 메타데이터와 보안·법적 예외 등이 적용된다. Self-Serve 조건과 모델 라이선스의 적용을 확인했고 개인 합성 검증을 금지하는 별도 조항은 찾지 못했다. [모델](https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/) · [Free 가용성](https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/) · [가격](https://developers.cloudflare.com/workers-ai/platform/pricing/) · [한도](https://developers.cloudflare.com/workers-ai/platform/limits/) · [데이터 정책](https://developers.cloudflare.com/workers-ai/platform/data-usage/) · [REST](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/) · [Self-Serve 조건](https://www.cloudflare.com/terms/)

기존 로컬 토큰은 사용자 토큰 검증에서 활성 상태였다. 구독 조회는 해당 권한이 없어 403으로 끝났다. 현재 Free 사용량·결제 상태를 확인하지 못한 상태에서는 새 실호출을 시작하지 않는다. 연결된 Vercel·Neon에서 기존 Workout 운영에 사용된 프로젝트만 확인했다. 승인된 별도 Preview 프로젝트, 합성 DB, 격리 Clerk 테스트 인스턴스와 세션이 확인되면 코드 SHA, 환경변수 범위, 접근 보호 및 무료 플랜을 사전 대조한다. 기존 운영 프로젝트와 DB에는 접속하거나 변경하지 않는다. [Vercel 환경](https://vercel.com/docs/deployments/environments) · [시스템 변수](https://vercel.com/docs/environment-variables/system-environment-variables) · [Hobby](https://vercel.com/docs/plans/hobby)

## 완료 기준

| ID | 요구 및 검증 |
| --- | --- |
| B-01 · AC-08/09 | 환경 조립과 명시적 Preview·격리 설정. 비활성·잘못된 모델·키·운영 전달 시 추론 0건 및 기존 앱 회귀. 실제 배포·계정 확인은 별도 증거가 필요하다. |
| B-02 · AC-07 | HTTPS 캡처에서 공개 문장과 유한한 변형만 재구성. 위험 입력·헤더·DB 전송과 리디렉션 0건. |
| B-03 · AC-11/13 | 서로 다른 이벤트 루프·실패 종료, 요청당 1회, 공급자 5초·전체 8초·기존 오류 계약. 실제 Preview 지연은 별도 실측. |
| B-04 · AC-07/08 | A1 P1-01/P1-02, 전체 배치, 인증·버전·기한·멱등성 회귀. |
| B-05 · AC-08/12/13 | 기존 A2 Chromium 및 실제 연결 모드 표기·공개 안내, 초안 및 운동 서비스 독립성. |
| B-06 · AC-09~13 | 확인된 Free 계정 및 격리 Preview에서 별도 실행. 64건 전수, 29/32 및 44/48 이상, 모호한 요청의 서비스·토큰 0건, 실제 화면 왕복, 30건 이상 정상 p95 8초, 무료 사용량 전후, Mac 독립 확인. |
| B-07 · AC-08 | 격리 PostgreSQL·Chromium 전체, 오프라인 64건, 평가기·기본 보안·diff 및 최종 PR CI. |

## 필수 테스트

실패 테스트를 먼저 실행한다. 이후 `workout-mcp`의 `python -m pytest -q tests`, 저장소 루트의 `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01`, 기존 격리 HTTP 오프라인 64건, `./scripts/security-check.sh` 및 `git diff --check`를 실행한다. 온라인 실호출은 승인·계정 상태·격리 자원이 확인된 뒤 별도로 한 차례 전수 실행하고 전체 시도를 집계한다. 브라우저와 모의 결과는 실호출 통계와 구분한다.

## 승인 후 변경 기록

본 명세는 사용자의 B 요청을 구현 범위로 기록한다. 미확인 배포·실호출·과금 조건은 승인이나 성공으로 기록하지 않는다. 신규 외부 계약·운영 권한·실제 사용자 데이터 전송은 추가 승인 범위다.
