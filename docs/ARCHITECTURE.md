# 시스템 구조와 모듈 책임

이 문서는 [기준 커밋](REQUIREMENTS.md)의 구현을 설명한다. 세부 처리 규약과 파일 형식은 각 모듈의 설계 문서와 계약 테스트를 확인한다.

## Job Search MCP와 시작 환경

```mermaid
flowchart LR
    Host["ChatGPT · Work"] -->|"사용자 요청 · 판정"| MCP["Job Search MCP"]
    Host -->|"권한 있는 조회"| Notion["Notion 근거"]
    Input["로컬 스냅샷 · staged batch · 첨부"] --> MCP
    Start["job-serch/start.sh · start_mcp.py"] -->|"Secure MCP Tunnel · stdio"| MCP
    MCP --> Harness["검증 하네스"]
    Harness --> Collector["Build → Collect → Pack"]
    Collector --> Review["v11 평가 큐 · SQLite"]
    Review --> Outputs["검증된 순위 · 근거 CSV"]
    Outputs -->|"상태와 결과 바이트"| MCP
```

| 모듈 | 책임 |
|---|---|
| [`mcp_server/server.py`](../job-serch/mcp_server/server.py) | Python MCP SDK 도구·리소스 정의, 입력 계약과 요청 라우팅. stdio와 별도 Streamable HTTP 진입점이 있다. HTTP 프로필은 설정된 인증을 요구한다. 인증된 `get_notion_sources`가 설정에서 확인한 UUID를 반환하며 Work 이벤트는 인증된 HTTP 프로필에서 사용한다. |
| [`runner.py`](../job-serch/mcp_server/runner.py), [`harness/run.py`](../job-serch/harness/run.py) | 입력 검증·저장, 실행 및 재개, 단계별 manifest·해시와 산출물 검증. 하네스는 원본 추출·수집·배치·출력 스크립트를 호출한다. |
| [`review_flow.py`](../job-serch/mcp_server/review_flow.py), [`review.py`](../job-serch/mcp_server/review.py), [`events.py`](../job-serch/mcp_server/events.py) | 평가 기준 지문, 임대·판정 체크포인트·진행률, 승인된 이벤트 구독과 전송을 담당한다. 평가 완료 후 하네스가 Outputs를 검증한다. |
| [`launcher.html`](../job-serch/mcp_server/launcher.html), [`review_dashboard.html`](../job-serch/mcp_server/review_dashboard.html) | MCP Apps의 시작 UI와 진행률 UI. 선택된 호스트에 사용자 시작 의사를 전달하고 도구 상태를 표시한다. |
| [`job-serch/start.sh`](../job-serch/start.sh), [`start.sh`](../start.sh), [`start_mcp.py`](../job-serch/mcp_server/start_mcp.py) | 모듈 Bash 진입점이 Python 런처로 위임하고 루트 스크립트는 호환용이다. 모듈 가상환경을 기본으로 사용하되 기존 루트 환경만 있으면 유지한다. 체크아웃, 잠금·중복 실행, 가상환경·해시 고정 의존성, Keychain 또는 운영 키 입력 및 터널 진단·시작을 조정한다. |

Notion 근거는 연결된 호스트에서 읽고 서버에는 지원 회사 배열, 실제 조회 범위 및 필요한 지문을 전달한다. 로컬 Run과 SQLite가 재개에 필요한 상태를 갖는다. 진행률 조회와 사용자에게 결과 파일이 전달됐는지는 각각 확인한다. 원격 실행용 [수동 Workflow](../.github/workflows/job-search-remote.yml)는 별도의 승인된 입력 경로다. [MCP 운영 가이드](../job-serch/mcp_server/README.md) · [평가 설계](../job-serch/EVALUATION-V11.md)

## Workout MCP와 웹앱

| 모듈 | 책임 |
|---|---|
| [`app.py`](../workout-mcp/app.py) | Vercel용 FastAPI 진입점. OAuth 보호 자원 메타데이터, Streamable HTTP MCP와 브라우저 라우트의 대상을 구성한다. |
| [`backend/oauth.py`](../workout-mcp/backend/oauth.py), [`backend/web.py`](../workout-mcp/backend/web.py) | MCP 액세스 토큰과 Clerk 브라우저 세션 토큰을 각각 검증한다. 웹은 `/app`과 `/api/tool`을 제공한다. |
| [`backend/mcp_server.py`](../workout-mcp/backend/mcp_server.py), [`frontend/widget.html`](../workout-mcp/frontend/widget.html) | MCP 도구와 위젯 UI. 웹 로그인 셸이 동일 UI에 연결된다. 위젯 전용 실행과 모델에서 호출하는 루틴 변경의 범위를 구분한다. |
| [`backend/neon_service.py`](../workout-mcp/backend/neon_service.py), [`backend/postgres_store.py`](../workout-mcp/backend/postgres_store.py) | 사용자별 초안·기록·저장 확인과 루틴 상태를 PostgreSQL에 저장한다. 발급자와 사용자 식별자로 owner를 일관되게 계산한다. |
| [`scripts/import_drive.py`](../workout-mcp/scripts/import_drive.py) | 레거시 Drive 엑셀 기록을 승인된 계정으로 이관하는 별도 운영 도구다. |

두 인증 채널은 동일한 운동 서비스와 owner 경계를 사용한다. 기록 저장은 초안 → 미리보기 → 확인이며, 루틴 변경은 별도의 버전과 제안 토큰을 사용한다. 합성 미리보기와 격리 SQL 테스트를 운영 연결과 구분한다. [Workout 상세 구조와 테스트](../workout-mcp/README.md)

## Job Pipeline과 Job Motivation

| 구성 | 데이터 흐름 및 책임 |
|---|---|
| [Job Pipeline](../plugins/chatgpt-job-pipeline/README.md) | Skills-only 코디네이터. 공고·공식 회사 근거와 승인된 Notion·GitHub 근거, 사용자 원본을 읽는다. T0–T6의 `stage_gate.py`가 증거·순서를 확인하고 `docx_guard.py`가 지원 형식의 문서 보존 조건을 검증한다. 결과는 별도의 이력서와 자기소개서다. 파일 처리와 문서 렌더링은 사용 환경의 기능에 의존한다. |
| [Job Motivation](../plugins/chatgpt-job-motivation/README.md) | ChatGPT 웹에서 공고 URL 또는 포스터를 받아 회사·직무 및 Notion 경험을 확인한다. 공고별 자기소개서용·이력서용 문안 두 행과 입력·검증 상태를 채팅에 제공한다. ZIP은 [패키징 스크립트](../plugins/package_job_motivation.py)로 만들고 CI에서 일치 여부를 검사한다. |

## 보안·검증 경계

[기본 보안 Workflow](../.github/workflows/security.yml)는 PR의 변경 범위와 현재 소스의 보안 정책을 확인하고, 격리 PostgreSQL로 Workout 회귀를 실행한다. [보안 스크립트](../scripts/security-check.sh)는 Git Index와 작업 트리를 각각 검사하며, [공개 전 심화 Workflow](../.github/workflows/public-release-audit.yml)는 접근 가능한 Git 이력과 추가 스캐너를 사용한다. CI가 보는 소스 SHA와 검사 모드를 결과에 남긴다.

Job Search와 Workout의 잠금 파일은 런타임 설치와 CI가 같은 Python 버전 조건에서 같은 의존성을 선택하도록 한다. 운영 호환성, 과거 이력의 개인정보와 외부 코드 권리는 별도 공개 판단 근거다. [보안 운영 가이드](../security/REMEDIATION.md) · [공개 점검표](../security/PUBLIC_RELEASE_CHECKLIST.md)
