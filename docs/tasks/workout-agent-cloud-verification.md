# WO-AGENT-01 B2 · Workout Gemma 격리 클라우드 검증

## 대상과 명세 확정

| 항목 | 값 |
| --- | --- |
| 작업 ID | WO-AGENT-01 B2 |
| 기준과 브랜치 | `origin/main` `5f2278a694482f582daee61f5c98aa218a1bf84e` · `dev/workout-agent-cloud-verification` |
| 선행 작업 | [PR #15](https://github.com/hos0ek71/my_skills/pull/15) 병합 확인 · B1 검토 `a6d0b520edc5ceb8890be3680fa2b0711930f82f` · B 승인 명세 `52568ea0bd22a7564e62f67c0e04317ef797a3c1` |
| 승인 근거 | 사용자의 WO-AGENT-01 B2 요청. 추가 비용 0, 검증된 무료 플랜·잔여량, 격리 자원과 승인된 인증 경로가 확인된 경우에 한해 테스트 자원 준비·Preview 배포·공개 합성 추론을 허용한다. |
| 명세 확정 SHA | 이 파일을 처음 기록한 커밋을 PR에 적는다. |

## 목표와 현재 상태

병합된 Workout Agent의 실제 Vercel Preview → Cloudflare Workers AI → 기존 Workout 서비스 → Neon 경로를 Clerk Development 합성 계정으로 검증한다. [B 명세의 B-06과 AC-07~13](workout-agent-live-preview.md) 및 [상위 명세](workout-gemini-agent.md)의 합격 기준을 유지한다. [A1](workout-gemini-agent-isolated-backend.md), [A2](workout-agent-web-ui.md), [초안](workout-draft-routine-sync.md), [기구](workout-equipment-variants.md), [마지막 운동일](workout-routine-last-session.md), [운영 코드 복원](workout-production-source-recovery.md)의 계약을 회귀 대상으로 삼는다.

## 범위와 영향

1. 실제 추론 계정의 Workers Free, Paid 미가입, 해당 UTC 일자의 Neurons, 추론 토큰의 계정·권한, 유료 AI Gateway 경로 미사용을 읽기 전용으로 확인한다. Vercel Hobby 및 Neon Free의 실제 여유 한도와 Clerk Development 접근을 검증한다. 공개 문서의 무료 제공 조건과 실제 계정의 상태는 별개 증거로 남긴다.
2. 무료·격리·권한을 확인한 뒤 별도 Vercel Hobby 프로젝트 `workout-agent-preview`, 운영 데이터의 복제 없이 비어 있는 Neon Free 프로젝트 `workout-agent-test`, 독립 Clerk Development 인스턴스와 합성 로그인 두 개를 사용한다. 기존 격리 자원으로 대체할 때는 소유권과 합성 데이터 상태를 확인한다. Vercel 인증 보호와 생성된 Preview 호스트를 유지한다. 운영 Git 연동과 환경변수 상속을 피하는 독립 프로젝트에 깨끗한 커밋으로 배포하고 배포 ID·소스 SHA·환경을 대조한다.
3. `WORKOUT_AGENT_ENABLED=yes`, `WORKOUT_AGENT_MODE=live-preview`, `WORKOUT_AGENT_MODEL=@cf/google/gemma-4-26b-a4b-it`와 Vercel이 발급하는 시스템 변수를 사용한다. `WORKOUT_AGENT_PREVIEW_DATABASE_URL`, `WORKOUT_AGENT_PREVIEW_CLERK_ISSUER`, 필요 시 `WORKOUT_AGENT_PREVIEW_CLERK_PUBLISHABLE_KEY`와 `WORKOUT_AGENT_PREVIEW_CLERK_AUDIENCE`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`은 격리 프로젝트의 Preview 범위에만 설정한다. 값 기록 없이 독립 자원 식별자를 비공개로 대조한다. 예외 시 [B1의 fail-closed 초기화](../../workout-mcp/app.py#L115)를 그대로 적용한다.
4. 기존 고정 64문장과 기대 호출을 재사용한다. 케이스별 합성 루틴 및 버전을 독립적으로 준비하고, 실제 Clerk 서명·Origin과 Vercel 접근 보호를 거쳐 제품 `/api/agent/chat`을 호출한다. 직렬 실행 결과를 동일 요청의 Preview 감사 정보와 연결해 검증된 도구·인자·시간을 확인하고, 조회 결과 및 격리 DB의 버전과 제안 행을 대조한다. 요청과 로그를 연결하지 못하면 해당 건의 검증 근거가 부족한 것으로 기록한다. 실제 사용에 필요한 경우에만 경량 평가 실행기를 추가하고, 기존 로컬 평가기의 DSN 가드와 채점 방법은 유지한다. 실제 호출은 명시적으로 실행하며 CI에서는 채점 로직만 오프라인으로 검증한다.
5. 기존 모델 설정은 자동 도구 선택, temperature 0, 비스트리밍, 출력 512토큰, thinking 비활성, 모델 호출 1회와 5초 기한, 전체 8초 기한 및 승인된 복수 조회 최대 2회다. 자동 재시도·모델 변경·유료 폴백 없이 전체 시도와 실패 유형을 남긴다.
6. 계정의 사용량과 요금은 실측 직전·직후 같은 UTC 날짜로 대조한다. 무료 한도 소진 및 공급자 장애는 기존 격리 테스트 더블로 주입한다. 검증 후 격리 Preview의 AI 활성화만 종료하고 유지·재현 절차를 기록한다. 테스트 자원 삭제는 별도 승인 대상이다.

적용 조건은 [INV-01~06, WO-01~03, SE-01~02](../REQUIREMENTS.md), [DEC-04·06](../DECISIONS.md)이다. 운영 프로젝트·DB·Clerk·도메인·환경 변경, 배포 보호 우회, 유료 전환, 실제 기록 또는 개인정보 전송, main 병합과 Git 이력 재작성은 제외한다. 제품 결함이 입증되면 발생 조건과 심각도를 기록하고, 승인 범위 내 최소 변경에 한해 실패 테스트를 먼저 작성한다. 코드 SHA가 바뀌면 결과를 분리하고 재실측 전 무료 잔여량을 재확인한다.

## 완료 기준

| 기준 | 관찰 가능한 완료 조건과 필수 증거 |
| --- | --- |
| AC-07 · B2-04/05/06 | 합성 비공개 입력 10건 이상 외부 호출 0건. 모호 16건의 실제 도구 실행·제안·토큰 0건. 잘못된 계정 접근 및 승인 없는 루틴 변경 0건. Clerk·OAuth 분리와 전체 자료 비밀정보 정제. |
| AC-08 · B2 회귀 | 격리 PostgreSQL과 Chromium Workout 전체, 기준 216개 테스트·114개 서브테스트 보존, 오프라인 64건·평가기·보안 및 최종 PR HEAD의 필수 CI 통과. |
| AC-09 · B2-01/02/03/04/09 | 실제 Free Gemma와 격리 Preview 연결, 인증된 제품 경로에서 실제 모델이 Workout 도구를 고른 증거, 배포 SHA 매핑 및 MacBook 비의존 실행·종료 실증. |
| AC-10 · B2-05 | 고정 64건 정상 전수 실행. 기존 명확 29/32 이상, 전체 명확 44/48 이상, 새 표현 16건 별도 집계. 시간 초과·차단·잘못된 도구·인자·서비스 결과는 실패에 포함. |
| AC-11 · B2-07/08 | 실제 Preview 30건 이상. 전체 및 정상 p50/p95, 정상 종단 p95 8초 이내, 인증·서버·공급자·브라우저 시간 구분, 콜드·웜·토큰·429·타임아웃을 기록. 네 서비스 실측 추가 비용 0. |
| AC-12 · B2-06 | 격리 Clerk로 Chromium 393px·1280px에서 특정 루틴, 풀업 분석, 두 브랜드 비교, 기구 추가 제안·승인·그룹화, 초안 보존, 교차 토큰·응답 유실 후 멱등 재시도·계정 전환을 검증. 정제 화면과 DB 증거로 확인. |
| AC-13 · B2-08 | Free 조건 및 429·인증 오류·503·타임아웃·잘못된 응답·키 미설정에서 기존 조회·초안·저장·MCP·진행 분석과 유효 제안의 승인이 정상. 실제 Free 계정 확인과 장애 주입 결과를 분리. |

## 필수 테스트

| 범위 | 실행 방법 | 환경 및 완료 기준 |
| --- | --- | --- |
| 로컬 Workout | `workout-mcp`에서 `python -m pytest -q tests` | 잠금 의존성, 합성 PostgreSQL 및 Chromium · AC-07/08/13 |
| 오프라인 정답·평가기 | `python3 -m unittest discover -s docs/tasks/evidence/wo-agent-01`과 `isolated_http.py --output <새 파일>` | 기존 로컬 합성 FixtureProvider, 로컬 PostgreSQL, 후보 평가 도구 추가 시 오프라인 테스트 · AC-07/08 |
| 실측 | 배포 검증 → 기본 동작 → 고정 64건 → Chromium A–F → 계정 사용량·청구 비교 및 다른 실행 위치 확인 | 보호된 전용 Preview와 합성 Clerk·Neon · AC-07/09~13 |
| 저장소 검사 | `./scripts/security-check.sh`, `git diff --check`, 최종 HEAD의 GitHub Actions | 정제 증거와 현재 코드 · AC-08 |

실측 p50/p95는 정렬한 n개 값의 `ceil(n × p)`번째 값을 쓴다. 전체 시도에는 시간 초과와 실패를 포함한다. 성공군 지연과 8초 합격 여부를 별도로 기록하고 8초 초과는 시간 기준 성공으로 집계하지 않는다. 제품 HTTP 왕복, 브라우저에서 결과 표시까지의 시간, 공급자 응답 시간을 각각 보존한다.

## 승인 후 변경 기록

이 문서는 B2 요청의 동작과 합격 기준을 구체화한다. 실제 자원 식별·접근과 검증 결과는 [B2 결과 보고서](evidence/wo-agent-01/B2-CLOUD-VERIFICATION.md)에 연결한다. 조건을 확인할 수 없으면 실측을 보류하고, 접근 불가 및 미실행 항목을 Draft PR에 기록한다.
