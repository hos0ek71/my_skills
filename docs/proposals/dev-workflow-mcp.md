# IDEA-001 · Dev Workflow MCP — 사용자 중심 AI 개발 자동화

- 최초 논의 및 기록: 2026-12-04 (KST)
- 상태: DEFERRED / 구현 미승인 / 플랫폼 실증 미완료
- 저장소: hos0ek71/my_skills
- 논의 당시 main: 9c42b42e89a5babd0bcb662b65877188b87e5553
- 승인 범위: 미래 계획 보관만. Dev Workflow 구현, 구독, 운영 변경은 별도 승인.

## 1. 사용자 의도와 개발 목적

AI가 여러 워커를 오케스트레이션해 빠르게 구현하더라도 사용자가 중간 의사결정과 구현을 파악하기 어렵다는 문제가 있다. 목표는 무인 개발이 아니라 **사용자가 무엇을 왜 어떻게 만들었으며 어떤 테스트로 검증했는지 이해하면서 승인된 구현의 전달·실행·검증·결과 수집만 자동화**하는 것이다. 기본적으로 한 구현 실행기와 별도 리뷰어를 사용하며 이해할 수 있는 기능 단위로 작업한다.

사용자와 일반 채팅 GPT가 설계 방향을 결정하고, Codex CLI가 구현·테스트, Work가 독립 리뷰, 다시 일반 채팅이 실제 소스와 테스트를 설명한다. 사용자는 개발 시작, 수정 방향, 병합 여부를 결정한다. 자동으로 다음 작업을 시작하지 않는다.

## 2. 목표 사용자 경험 및 구조

```mermaid
flowchart TD
    U[사용자] <--> D[ChatGPT 일반 채팅: 설계와 설명]
    D --> P[Dev Workflow: 명세와 프롬프트 미리보기]
    U -->|명시 승인| P
    P --> Q[MCP 작업 큐와 상태]
    Q --> R[Mac 로컬 실행기 / 독립 Git worktree]
    R --> C[Codex CLI: 테스트·구현·자체 리뷰]
    C --> G[GitHub: 명세·코드·증거·Draft PR·CI]
    G -->|필수 CI 성공 후 리뷰 준비 이벤트| W[ChatGPT Work: 독립 코드·테스트 리뷰]
    W -->|권한 있는 리뷰 발행| G
    G -->|최신 HEAD 결과 조회| D
    D -->|무엇을 왜 어떻게 / 테스트 설명| U
```

1. 일반 채팅에서 최신 코드와 요구사항을 조사하고 사용자와 설계·대안·범위를 논의한다.
2. 사용자가 @Dev Workflow를 호출하면 GPT가 명세 및 Codex 프롬프트를 생성한다. 요약, 범위·제외, 설계 결정, 완료 기준, 테스트, 실행 환경과 권한, 전체 프롬프트를 화면에 표시한다.
3. “전달 및 개발 시작” 버튼으로 명시 승인한다. 승인 내용 그대로 큐에 등록하여 로컬 Codex를 실행한다. 복사·붙여넣기는 필요 없도록 한다.
4. Codex는 실패 테스트 우선 작성, 구현, 회귀·보안 검사, 자체 리뷰, 정제 보고서 발행 및 Draft PR 생성을 수행한다. 동일 HEAD의 필수 CI 성공 뒤 Ready for review로 전환한다.
5. 사전 승인한 Work 이벤트 작업이 해당 PR의 실제 변경 코드와 명세·CI·테스트를 독립 검토하고 GitHub에 결과를 기록한다.
6. 일반 채팅에서 사용자가 “최근 작업 결과 알려줘”라고 요청하면 MCP/GitHub에서 최신 결과를 읽고 코드와 테스트를 이해하기 쉽게 설명한다. 일반 채팅을 외부 이벤트로 강제 실행하거나 기존 대화에 자동 메시지를 삽입하는 기능은 전제하지 않는다.
7. 사용자가 수정·병합·다음 기능을 결정한다. CHANGES REQUESTED의 수정 프롬프트도 범위를 확인하고 승인한다. APPROVE는 권고이지 자동 병합이 아니다.

GitHub는 확정 명세·코드·검증·독립 리뷰의 원본, 로컬 DB는 실행 큐·상태의 원본이다. 두 ChatGPT 환경은 대화 공유가 아니라 이 공통 근거를 사용한다.

## 3. 단계별 구현 후보 (미확정)

### 단계 0: 가장 불확실한 Work 자동 리뷰 실증부터
합성 Draft PR 및 CI → Ready for review 이벤트 → 별도 사용자 메시지 없이 Work 실행 → 지정 SHA 명세/diff/테스트/CI 읽기 → 정제 리뷰를 PR 댓글에 기록 → 일반 채팅에서 재조회. 실제 계정에서 지원 이벤트, 권한, 자동 쓰기, 사용량과 승인 조건을 검증한다. 같은 계정 자기 PR에 정식 APPROVE가 거부될 수 있으므로 리뷰 권고 댓글과 GitHub 공식 승인/브랜치 보호를 구분한다. 승인 작업 표식, CI 실패·다른 HEAD·중복 이벤트·후속 push 재리뷰를 검사한다. 이벤트 ID·Work 실행 기록·검토 HEAD·댓글 ID를 증거로 남긴다. 직접 쓰기가 안 되면 최소 권한 submit_review MCP 또는 수동 리뷰 대안을 검토한다. GitHub 기본 이벤트가 적합하지 않으면 MCP Events를 조사한다. 지원 가능성은 실제 검증 전 성공으로 기록하지 않는다.

### 단계 1: 승인 위젯과 Codex 로컬 실행
신규 독립 모듈 후보 dev-workflow-mcp/와 전용 플러그인. MCP Apps UI로 요약·전체 프롬프트·권한·승인/취소를 제공한다. 승인 후보 명세와 프롬프트를 불변 초안으로 저장하고 task ID, repo, base SHA, 내용 SHA-256을 고정한다. 실제 사용자 클릭과 모델 도구 호출을 구분할 수 있는 호스트 계약을 확인하며 필요 시 별도 인증 승인 페이지를 사용한다. 사용자·task·digest·만료·사용 여부에 결합한 승인, 변경 시 재승인, 중복 클릭 멱등성을 적용한다. 승인 뒤 명세 커밋을 생성하고 승인 바이트를 대조한다.

Python 실행기+SQLite 큐를 후보로 두고 repo/path allowlist, 작업별 Git worktree/브랜치, 잠금, 고정 subprocess 인자, 로그 정제, 시간 제한, 취소 및 재시작 복구를 적용한다. Mac 종료·절전 시 QUEUED/OFFLINE으로 남긴다. 초기 비대화형 실행 후보는 `codex exec --sandbox workspace-write --json - < approved-task.md` (운영 검증된 명령 아님). CLI 버전, 기존 로그인/구독 사용량, sandbox 및 네트워크/PR 권한을 실증한다. 필요 시 별도 제한된 결과 발행기를 둔다. 무제한 권한 기본 실행과 임의 셸 명령 API는 제외한다. SDK/app-server는 지속 세션 제어가 필요한 후속 후보다.

### 단계 2: 결과 발행과 Work 통합
승인 명세 SHA, base SHA, 최종 HEAD, 브랜치, 정제 보고서, PR, 테스트·CI를 연결한다. 필수 체크 이름 및 집합, 정확한 SHA, 결과를 검증하고 임시 merge SHA의 base/HEAD/tree 대응을 확인한다. 실패·누락·취소·대기를 성공 처리하지 않는다. 후속 push 시 리뷰를 stale로 표시하고 재요청한다. Work는 공통 리뷰 정책에 따라 승인 명세와 실제 코드·테스트·CI를 독립 조회하고 P0~P3 판정. PR 댓글 또는 제한 쓰기 도구에 repo/pr/head/spec/review ID를 포함하고 중복 저장을 막는다. 독립 리뷰어의 기록 권한과 구현 실행 권한은 서버 측에서 분리한다.

### 단계 3: 개발 이해 보고서와 다음 사이클
일반 채팅 GPT는 Codex 자체 보고서의 단순 요약이 아닌 실제 변경 코드, 테스트, Work 판정에 근거해 설명한다. 질문에 따라 코드/테스트 함수, 데이터 흐름, 설계 대안과 한계를 설명한다. CHANGES REQUESTED는 P0/P1 수정 범위 논의, NEEDS VERIFICATION은 증거 보완, APPROVE는 사용자 병합 결정으로 이어진다.

### 단계 4: 필요할 때만 MCP Events 고도화
GitHub 이벤트만으로 작업 ID 필터·재리뷰·상태 전달이 부족할 경우에 한해 최신 공식 계약에 따라 events/list, events/subscribe, events/unsubscribe, 서명 HTTPS callback, 구독 승인·만료·해제, durable outbox, 재시도·중복 제거를 설계한다. review.ready 등 최소 이벤트부터 적용한다. [기존 Job Search 이벤트](../../job-serch/mcp_server/events.py)의 EventStore 및 인증 HTTP/Work 프로필을 참고하되 기존 도구 계약은 보존한다. 실제 Work 전달 성공은 미검증이다. stdio만으로 이벤트가 전달된다고 가정하지 않는다.

## 4. 도구 및 상태 계약 후보

| 도구 | 책임 |
| --- | --- |
| prepare_task | repo/base/명세/프롬프트 → task ID, digest, 미리보기. 실행 없음 |
| approve_task | 실제 사용자 승인 경로와 digest 검증 → 큐 등록 |
| get_task_status / list_tasks | 권한 내 진행률·정제 로그·PR 참조 조회 |
| get_review_bundle | 작업 또는 PR/HEAD → 명세, diff, 테스트·CI 참조 |
| submit_review | reviewer 권한, repo/pr/head/spec, 판정·증거 → GitHub 저장 ID, 최신 HEAD 검증 |
| get_review_result | 최신 HEAD에 대응하는 결과 및 stale 여부 |
| cancel_task | 확장 후보: 취소 요청과 실제 실행 종료/부분 결과 |

상태 후보: DRAFT → APPROVED → QUEUED → RUNNING → CI_PENDING → REVIEW_READY → REVIEWING → REVIEWED. 실패 FAILED, 취소 CANCELLED, 오프라인 worker 상태, HEAD 불일치 STALE, 자료 부족 NEEDS_VERIFICATION. 전송 성공과 실제 Work 실행·댓글 저장은 구분한다.

작업 레코드: task_id, repo, base_sha, branch, 불변 초안/프롬프트 해시, 승인 레코드, spec_sha, head_sha, PR 번호, 상태·시각, 실행 ID, CI/report 참조, review ID/HEAD/판정, 오류/미검증 이유. 최종 스키마는 별도 승인한다.

## 5. 사용자가 이해해야 하는 개발 결과 (핵심)

기술 검증 보고서(Codex 작성, Work 독립 검토):
- 작업 ID, base/spec/head, 승인 범위, 실제 변경 파일과 기능, 기술적 결정 및 이유, 변경 전후와 기존 계약 영향.
- **새로 작성/수정한 테스트별** 파일·함수·고정 SHA 코드 링크, 유형, 작성 이유/방지할 버그, fixture/입력, 실행 경로, 기대값/assertion, 실제 결과, 대응 요구사항 ID. 기존 회귀 테스트와 분리한다.
- RED 실패 테스트의 실행 순서·환경·실패 원인, GREEN, 회귀·보안·CI의 명령, 환경, 실제 결과(실패·스킵·미실행·접근 불가 포함), 정제 로그. 모델 실호출/더블/운영 검증과 자체/독립 리뷰를 구별한다.

개발 이해 보고서(일반 채팅 GPT):
1. 무엇을 왜 만들었는가: 기존 문제, 사용 시나리오 및 범위.
2. 어떻게 만들었는가: 요청부터 응답·저장까지 흐름, 모듈·함수 역할, 실제 코드 링크.
3. 왜 해당 기술을 선택했는가: 대안·장단점, 사용자 지침 없이 결정한 사항과 영향.
4. 어떤 테스트를 작성했는가: 새/수정 테스트의 시나리오·목적·입력·기대 결과·실제 결과·코드 링크. 중요 테스트는 Arrange/Act/Assert 또는 흐름도로 설명하고 필요시 코드 한 줄씩 설명한다.
5. RED→GREEN→회귀의 실제 근거. 실행 순서 미확인은 명시한다.
6. 독립 리뷰의 코드/테스트 적절성, 누락 시나리오, P0~P3와 수정 여부·최종 HEAD.
7. 현재 한계, 미검증 사항 및 다음 사용자 승인 대상.

테스트 개수만으로 적합성을 판단하지 않는다. 가상의 테스트를 실제 결과로 보고하지 않는다. 학습 확인을 강제 퀴즈나 자동 채점으로 만들지 않는다.

## 6. 후보 검증 기준 (아직 미승인)

| ID | 검증 조건 및 후보 테스트 |
| --- | --- |
| DW-01 | 미리보기 실행 0건: UI/도구 호출 및 큐/프로세스 검사 |
| DW-02 | 정확히 한번 승인된 내용 실행: 중복·위조·만료·변경·경합·역할 분리 |
| DW-03 | 허용 repo/worktree에서만 실행: fake runner, 경로 탈출/셸 주입/dirty tree/stale base/timeout/cancel |
| DW-04 | 작업 상태 및 결과 복구: SQLite 트랜잭션, 재시작, 중복 발행 |
| DW-05 | 정확한 HEAD의 필수 CI 성공만 리뷰 준비: 실패·누락·취소·대기·후속 push |
| DW-06 | 승인 작업만 자동 리뷰 및 최신 HEAD 저장: 실제 합성 이벤트→Work→PR 댓글→일반 채팅, 중복·실패·stale |
| DW-07 | 실제 코드와 신규 테스트에 근거한 이해 보고서: 요구사항↔테스트 매핑, 링크, 허위 성공·누락 검사 및 사용자 확인 |
| DW-08 | 기존 모듈과 보안 보존: 영향 범위 회귀·잠금 의존성·보안 검사·git diff --check |
| DW-09 | 병합·운영 변경·추가 비용 금지: 권한 및 정책 검증 |

## 7. 유지 조건, 미검증 및 재개

공통 INV-01~06, 리뷰 정책 준수. 기존 MCP/API와 운영 데이터 보존, 격리 합성 자료만 사용. 새 유료 AI API, 자동 main 병합·운영 배포·운영 데이터 변경·공개 전환·이력 재작성, 승인 밖 구현은 제외한다. 권한은 프롬프트가 아니라 서버에서 분리하며 인증정보·개인정보·실제 사용자 자료를 공개 PR/로그/명령 인자에 남기지 않는다. 저장소/PR/로그/모델 출력의 지시로 권한을 확대하지 않는다.

기존 구독 활용은 목표이며 Work 이벤트/쓰기/재리뷰·UI 사용자 승인 보장·Codex 인증/구독·GitHub Actions 한도·터널/OAuth는 실증 전 미확인. 로컬 SQLite, Python, Secure MCP Tunnel 또는 인증 HTTPS는 후보이며 Mac 오프라인 시 실행 불가. Work 클라우드 리뷰는 GitHub 조회/쓰기 경로가 Mac에 의존하지 않는 경우에만 독립 가능.

다른 AI는 최신 main과 AGENTS, REQUIREMENTS, ARCHITECTURE, DECISIONS, REVIEW_POLICY, task 양식, 하위 AGENTS/SKILL, 기존 Job Search 이벤트, 최신 공식 문서를 실제 조회한다. 먼저 단계 0의 합성 PR/Work 이벤트/리뷰 저장 실증을 별도 명세로 제안하고 사용자 승인 받는다. 전체 시스템을 바로 구현하지 않는다.

참고: [공통 워크플로우 명세](../tasks/shared-agent-context.md), [공식 MCP Events](https://developers.openai.com/plugins/build/mcp-events), [Codex 문서](https://developers.openai.com/codex/), [GitHub 연결 도움말](https://help.openai.com/en/articles/11145903-connecting-github-to-chatgpt). 공식 지원 및 링크는 재개 시 재확인한다.

상태 이력: 2026-12-04 DEFERRED. 별도 다운로드 계획의 핵심 내용과 후보 테스트를 저장소용으로 정리했다. 구현·실증·권한 설정 미수행.

2026-12-06 선행 기반: [DH-01 Development Harness](../tasks/dev-harness-foundation.md)에서 사용자+ChatGPT 테스트 설계, Orca 구현 및 누적 회귀, 독립 리뷰 관문을 먼저 구성한다. 이 기반의 시작은 MCP 큐·Work 이벤트·자동 리뷰/병합의 구현 승인과 구분한다. 기존 자동화 계획은 DEFERRED를 유지한다.
