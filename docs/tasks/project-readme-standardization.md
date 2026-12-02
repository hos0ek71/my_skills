# DOCS-02 · 프로젝트별 README 표준화 및 기술 문서 정리

## 대상과 명세 확정

| 항목 | 값 |
| --- | --- |
| 작업 ID | DOCS-02 |
| 작업 기준 커밋 SHA 및 대상 브랜치 | `18f39d2d7c3b1e40fa58050ac2d792b632593f3f` (`origin/main`) |
| 작업 브랜치 | `dev/project-readme-standardization` |
| 요청 또는 승인 근거 | 사용자가 제시한 12개 공통 목차, 작성 기준, 검증 및 제출 조건을 적용한다. 명세를 제시한 뒤 사용자가 “진행해”라고 승인했다. |
| 승인된 명세 확정 SHA | 이 파일을 승인 상태로 기록한 커밋의 SHA를 PR에 기재한다. |

## 목표와 현재 문제

- 채용공고 검색, 지원서 작성, 운동 기록의 README를 같은 순서로 읽을 수 있게 한다. [PR #4](https://github.com/hos0ek71/my_skills/pull/4)에서 확정한 루트 README의 소개와 프로젝트 안내는 유지한다.
- 기준 커밋에서 Job Search는 macOS 터널 절차가 중심이고, `resume-forme`는 스킬 목록이 중심이며, Workout은 개발·운영 내용을 별도 목차로 설명한다. 프로젝트마다 코드와 테스트가 보장하는 범위를 대조해 공통 구조 안에 담는다.

## 범위와 영향

- `job-serch/README.md`, `resume-forme/README.md`, `workout-mcp/README.md`에 아래 공통 H2를 적용한다. 상세 절차는 H3 이하, 명령은 언어를 지정한 코드 블록, 아키텍처는 Mermaid `flowchart`, 경로 목록은 `text` 디렉터리 트리로 작성한다.
- `docs/README_TEMPLATE.md`에 목차와 섹션별 작성 기준을 담고, 루트 `README.md`의 공통 개발 안내에 한 줄로 연결한다.
- 기존 설치·운영 명령과 인증·저장·보안 안내를 문서 안에서 재배치한다. 연결된 상세 문서와 기존 앵커는 유지한다. 제목을 바꾸는 경우 호환 앵커를 제공하거나 참조하는 Markdown 링크만 수정한다.
- 보존 조건은 [공통 불변 조건, JS-01~04, WO-01~03, JP-01~03, SE-01 및 ST-01](../REQUIREMENTS.md)을 따른다. 변경 가능 파일은 명세, README, 이동한 앵커를 참조하는 Markdown으로 제한한다. 코드, MCP·API, DB, CI, 의존성, 운영 데이터와 배포는 제외 범위다.
- 문서 예제에는 가상 값과 경로 변수만 사용한다. 로컬 검증에서는 합성 픽스처와 임시 환경을 사용한다. 명세 승인 후 구현·검증·커밋·PR을 진행하며 `main` 병합과 운영 배포는 별도 승인 사항이다.

### 공통 목차

1. 프로젝트 소개
2. 핵심 기능
3. 시스템 아키텍처
4. 저장소 구성
5. 최초 설치
6. 터널 시작
7. 매번 실행
8. Work 실행
9. 데이터 저장 구조
10. 검증 결과
11. 보안 및 한계
12. 개발 로드맵

각 문서에서 사용자 목적과 기능·기술 스택, 모듈 간 흐름과 파일 역할, 준비와 사용, 입력부터 결과까지의 저장 구조를 설명한다. 검증에는 실행 대상 SHA, 출처, 실제 결과와 미검증 범위를 기재한다. 로드맵은 구현 완료, 근거가 있는 승인 계획, 기존 문서에 남은 미확정 제안으로 나눈다. 해당하지 않는 항목은 제목을 유지하고 지원 여부와 실제 사용 경로를 적는다.

### 프로젝트별 조사 근거

| 프로젝트 | 확인한 구현과 문서의 기준 | Work·터널 기록 범위 |
| --- | --- | --- |
| Job Search | `start.sh`와 `start_mcp.py`의 실행·갱신, `server.py`의 stdio·HTTP 진입점, `runner.py`와 `harness/run.py`의 단계 및 산출물 검증, 평가 큐·이벤트 구현과 테스트를 대조한다. [스킬](../../job-serch/SKILL.md) · [서버 운영 가이드](../../job-serch/mcp_server/README.md) · [하네스 계약](../../job-serch/harness/README.md) · [평가 설계](../../job-serch/EVALUATION-V11.md) | stdio 터널과 별도 OAuth HTTP 경로를 설명한다. Work 이벤트 구독·권한과 오프라인 계약 검증을 기록하고 실제 Work 후속 실행·사용자 파일 수신은 미검증으로 표시한다. |
| Resume Forme | 스킬 명세에서 Orca·herdr 분기, Codex 작업 단계, 회사 폴더의 상태와 산출물, 원본 보존 규칙을 확인한다. [로컬 코디네이터](../../resume-forme/job_pipeline/SKILL.md) · [herdr 운영 절차](../../resume-forme/job_pipeline/references/backend-herdr.md) · [작업 명세](../../resume-forme/job_pipeline/references/task-specs.md) · [별도 ChatGPT 어댑터](../../plugins/chatgpt-job-pipeline/README.md) | 로컬 워커 백엔드로 실행한다. 이 프로젝트의 전용 터널이나 Work 실행 경로는 명시되어 있지 않으며 별도 ChatGPT 어댑터의 실행 범위와 검증 결과를 구분한다. |
| Workout | FastAPI의 `/mcp`와 웹 라우트, 토큰 검증, 위젯, `NeonWorkoutService`와 PostgreSQL, 합성 UI·OAuth·계정 분리 테스트를 대조한다. [앱 진입점](../../workout-mcp/app.py) · [웹 라우트](../../workout-mcp/backend/web.py) · [계정 분리 테스트](../../workout-mcp/tests/test_hosted_demo.py) · [레거시 모드](../../workout-mcp/docs/legacy-drive.md) | 기존 Vercel HTTPS와 Clerk 연결, 배포·도구 갱신·확인 예제를 보존한다. 별도 Work 이벤트 및 후속 실행 경로는 확인되지 않았다. |

### 승인 전 확인한 기준 브랜치 증거

| 영역 | 확인 결과 |
| --- | --- |
| Job Search | `18f39d2`에서 MCP·런처 오프라인 검사와 하네스 계약 및 추출·순위 테스트가 통과했다. [MCP 검사](https://github.com/hos0ek71/my_skills/actions/runs/46829638153) · [하네스 계약](https://github.com/hos0ek71/my_skills/actions/runs/46829638301) |
| Workout | `18f39d2`의 Repository security 실행에서 격리 PostgreSQL과 Chromium을 쓰는 Workout pytest 작업이 통과했다. [Workout 검사](https://github.com/hos0ek71/my_skills/actions/runs/46829638242/job/143283209307) |
| Resume Forme | `18f39d2`에 로컬 Orca·herdr 전 과정 실행 기록이 없다. 별도 ChatGPT 어댑터에 대한 Job Pipeline 회귀 단계는 과거 `2a71fd928b4f7d62d32c3b50a10c1c5e15e43eeb`에서 통과했다. [이전 어댑터 검사](https://github.com/hos0ek71/my_skills/actions/runs/46599926835) |
| 문서 | 기준 커밋의 추적 Markdown 104개에서 상대 경로 링크와 이미지 147개를 확인했고 검사에서 경로·앵커 오류가 없었다. |

## 완료 기준

| ID | 관찰 가능한 완료 조건 | 필수 테스트 또는 확인 방법 | 기대 결과 |
| --- | --- | --- | --- |
| AC-01 | 세 README의 H2 이름과 순서가 공통 목차와 일치한다. | Python으로 Markdown 제목 추출 및 목록 비교 | 세 파일의 H2가 각각 정확히 12개이며 순서가 같다. |
| AC-02 | 기능, 실행 방식, 권한 및 제약을 기준 커밋의 구현과 대조할 수 있다. | 소스, 스킬, 기존 운영 문서와 테스트에 대조하는 자체 리뷰 | 각 설명의 근거가 확인되고 기능 적용 여부가 명확하다. |
| AC-03 | 세 문서에 Mermaid 아키텍처와 디렉터리 트리가 있다. | Mermaid CLI로 각 다이어그램 렌더링, 트리 경로와 파일 역할 대조 | 세 다이어그램이 파싱되고 트리의 추적 경로가 존재한다. |
| AC-04 | 기존 설치·운영·보안 안내가 보존된다. | 기준 커밋의 설치·실행 코드 펜스 및 필수 옵션, 인증·데이터·보안 안내, 상세 링크를 대조 | 이동한 정보와 명령을 찾을 수 있으며 동작 의미가 유지된다. |
| AC-05 | 내부 링크와 앵커가 유효하다. | 추적 Markdown과 신규 Markdown의 상대 링크·이미지·제목/명시 앵커 검사 | 누락 경로·앵커가 0개다. |
| AC-06 | 실제 검증 결과와 미검증 사항을 구분한다. | 실행 SHA·워크플로우·작업 결과와 이 작업의 직접 실행 결과를 대조 | 과거 CI, 이번 검사와 운영에서 미확인인 항목을 구분한다. |
| AC-07 | 공통 README 템플릿을 열 수 있다. | 템플릿 H2과 프로젝트 README H2 비교, 루트 링크 확인 | 템플릿에 12개 목차와 작성 기준이 있고 루트에서 접근할 수 있다. |
| AC-08 | 문서 범위이며 보안·회귀 검증이 성공한다. | 파일 목록, `git diff --check`, `./scripts/security-check.sh --quick`, 하네스 테스트 | 변경 경로가 승인 범위에 있고 필수 명령의 종료 코드가 0이다. |

## 필수 테스트

| 범위 | 명령 또는 검증 방법 | 환경 및 픽스처 | 연결된 완료 기준 |
| --- | --- | --- | --- |
| 목차·내부 링크 | 임시 Python 검사에서 Markdown 토큰으로 H2와 링크를 검사한다. 로컬 경로 및 제목·명시 앵커를 확인한다. | 저장소 기준·작업 트리, 격리 `markdown-it-py` | AC-01, AC-05, AC-07 |
| 아키텍처 | 세 `mermaid` 코드 펜스를 추출하고 임시 환경의 Mermaid CLI(`mmdc`)로 렌더링한다. 주요 경로를 Git 파일 목록과 대조한다. | 임시 작업 디렉터리, Chromium | AC-02, AC-03 |
| 운영 문서 보존 | `git show`로 기준 README의 설치·실행 명령을 추출해 비교하고, 운영·인증·저장·보안 안내와 상세 링크를 검토한다. | 기준 SHA 및 작업 트리. 운영 명령은 문서 비교에 사용한다. | AC-02, AC-04 |
| Git 및 보안 | `git diff --check`와 `./scripts/security-check.sh --quick`을 실행한다. | 로컬 Git, Python 3, Gitleaks, zizmor, ShellCheck | AC-08 |
| Job Search 회귀 | `python3 -m unittest discover -s job-serch/harness/tests`를 실행한다. | 로컬 Python 3 및 기존 오프라인 합성 픽스처 | AC-08 |
| 결과 리뷰 | 기준 CI와 직접 실행 결과를 대조하고 AC별 증거와 미검증 사항을 PR 양식에 기록한다. | GitHub Actions, 로컬 검사, 자체 리뷰 | AC-02, AC-06, AC-08 |

## 승인 후 변경 기록

사용자 승인으로 이 명세의 범위와 완료 기준을 확정했다. 이후 범위를 조정해야 하는 경우 변경 내용, 사유, 검증 영향과 사용자 확인 근거를 기록한다.
