# 프로젝트 요구사항

[PR #18](https://github.com/hos0ek71/my_skiils_private/pull/18)이 병합된 보관 저장소의 main 커밋 `e5cf58c`를 기준으로 작성했다. 작업별로 승인된 명세의 기준 SHA와 검토 대상의 코드·테스트를 함께 읽는다. 상세 도구 목록, 파일 형식과 필드는 아래의 원본 계약을 따른다.

## 공통 불변 조건

| ID | 확인할 조건 |
|---|---|
| INV-01 | 기존 운영·사용자 데이터와 Run, SQLite, HTML, CSV, Neon DB, Notion 자료를 보존한다. 테스트는 합성과 격리 환경에서 실행한다. |
| INV-02 | 기존 MCP 도구 이름·입출력·권한과 웹 API 계약 및 저장 형식을 유지한다. 승인된 계약 변경은 명세와 회귀 테스트에 기록한다. |
| INV-03 | 운영 배포, 운영 데이터 변경, main 병합, 공개 전환 및 Git 이력 재작성은 사용자 승인을 받는다. |
| INV-04 | 테스트, 접근 및 산출물은 실행 결과와 증거를 기록한다. 실패, 범위상 미실행, 접근 불가와 성공을 구분한다. |
| INV-05 | 승인된 범위에서 구현하고 새 유료 API 의존성을 추가하지 않는다. |
| INV-06 | 개인정보, 실제 운영 식별자, 인증정보와 원본 사용자 자료를 공유 컨텍스트·PR·검증 출력에서 제외한다. |

## Job Search MCP

| ID | 동작과 유지할 조건 |
|---|---|
| JS-01 | 전용 입력 폴더, 승인된 첨부 객체 또는 준비된 배치로 검증 하네스를 구동한다. 입력 폴더는 기본적으로 전체 스냅샷을 사용하고 증분 모드는 요청이 명시된 경우에 사용한다. 원클릭 화면을 여는 동작은 읽기 전용이며 실제 분석은 사용자 시작 동작에서 진행한다. |
| JS-02 | 인증된 읽기 전용 `get_notion_sources`에서 검증된 데이터 소스 UUID를 받아 사용자가 연결한 Notion에서 지원 회사와 평가 근거를 조회한다. 서버는 회사명 배열과 실제 조회 범위를 검사한다. 평가 기준 지문이 맞아야 하며 공고 본문을 평가 자료로 취급한다. |
| JS-03 | Build → Collect → Pack → 판정 → Outputs 순서와 단계별 검증을 유지한다. v11은 평가 임대와 저장된 판정으로 재개한다. 실패한 Run을 재처리하거나 평가를 이전할 때 원본 Run을 유지한다. 명시적인 이전은 운영자 승인에 따른다. |
| JS-04 | 지원되는 호스트에서 승인된 Work 구독으로 진행을 이어갈 수 있다. 미처리 입력이나 확인할 수 없는 본문은 `partial` 근거로 남긴다. 최종 순위·근거 CSV는 행 수·바이트·SHA-256을 확인한다. |

근거는 [서버 사용 및 도구 계약](../job-serch/mcp_server/README.md), [v11 평가 설계](../job-serch/EVALUATION-V11.md), [검증 하네스](../job-serch/harness/README.md)와 [Job Search 스킬](../plugins/chatgpt-job-search/skills/job-search/SKILL.md)에 있다.

## Workout MCP

| ID | 동작과 유지할 조건 |
|---|---|
| WO-01 | ChatGPT 위젯과 브라우저 앱에서 루틴, 최근 기록과 목표를 보여 준다. MCP OAuth와 웹용 Clerk 세션 인증을 통해 동일 발급자·사용자의 데이터에 대해 같은 계정으로 접근한다. 다른 계정의 기록과 확인 토큰을 사용할 수 없어야 한다. |
| WO-02 | 초안 revision으로 동시 편집을 구분한다. 확정 저장은 미리보기와 만료되는 확인 토큰을 사용한다. 같은 토큰을 다시 보내도 기록이 중복되지 않는다. |
| WO-03 | 루틴 변경은 조회 → 제안 → 사용자 확인 후 적용 순서를 따른다. 루틴 버전과 기존 운동 기록을 보존한다. |

근거는 [Workout 계약과 데이터 모델](../workout-mcp/README.md), [Neon 저장소](../workout-mcp/backend/postgres_store.py), [계정 분리 테스트](../workout-mcp/tests/test_hosted_demo.py)에 있다.

## Job Pipeline

| ID | 동작과 유지할 조건 |
|---|---|
| JP-01 | 공고·기업과 승인된 경험 근거를 확인한 뒤 소재 배치, 문안 작성, 사실 검토와 문서 검증을 진행한다. T0–T6 단계는 확인한 증거로 완료한다. |
| JP-02 | 이력서의 상단 지원동기만 다루는 제약과 자기소개서 네 개 섹션의 원본 사실을 보존한다. 지원 자료는 이력서와 자기소개서 DOCX 두 개로 검증한다. Notion은 읽기 전용으로 사용하고 지원서 제출과 발송은 사용자 본인에게 맡긴다. |
| JP-03 | 사실 검토에서 확인 출처와 미확인 주장을 구분한다. 기존 선택형 API 검토는 명시적 동의 및 자격증명이 있는 경우에 한한다. 공통 개발·리뷰에는 선행조건이 아니다. |

근거는 [Job Pipeline 계약](../plugins/chatgpt-job-pipeline/README.md)과 [단계별 스킬](../plugins/chatgpt-job-pipeline/skills/job-pipeline/SKILL.md)에 있다.

## Job Motivation

| ID | 동작과 유지할 조건 |
|---|---|
| JM-01 | 채용 공고 URL이나 모집 포스터에서 회사와 직무를 확인하고 공식 사업 근거와 연결된 Notion의 사용자 경험을 대조한다. 실제 본인 기여와 읽은 범위를 표시한다. |
| JM-02 | 확인된 공고·직무별로 자기소개서용 지원동기와 이력서 상단용 짧은 문안을 채팅 표로 제공한다. 입력·중복·완료·보류·실패와 근거 누락을 구분한다. 수정 요청에서는 허용 범위와 답변 형식을 따른다. |

근거는 [Job Motivation 사용 가이드](../plugins/chatgpt-job-motivation/README.md)와 [작성 스킬](../plugins/chatgpt-job-motivation/skills/job-motivation/SKILL.md)에 있다.

## 보안 검사와 start.sh

| ID | 동작과 유지할 조건 |
|---|---|
| SE-01 | 기준 브랜치의 오프라인 CI는 하네스·MCP 계약, 런처, 패키지 및 관련 회귀를 검사한다. 권한·외부 입력·비밀정보를 다루는 변경은 대상 커밋에서 실제 사용 가능한 검사를 명세에 지정한다. 이력과 공개 적합성은 소스 변경의 기본 CI와 함께 별도 근거를 확인한다. |
| SE-02 | 기본 PR 검사와 전체 이력의 공개 전 심화 검사를 구분한다. 작업 트리와 Git Index의 실제 blob을 독립적으로 검사한다. 심화 검사 결과, 외부 코드 권리와 운영 호환성은 공개 판단에 포함한다. |
| ST-01 | `job-serch/start.sh`는 표준 stdio 터널 운영 진입점이며 루트 `start.sh`는 호환 위임을 유지한다. 신규 환경은 `job-serch/.venv`를 사용하고 기존 루트 환경만 있으면 이를 보존한다. 기본 갱신은 깨끗한 로컬 main에서 fast-forward만 허용한다. `--no-update`, `--check`, `--test`의 동작과 기존 실행 잠금, 키 보호와 마스킹을 유지한다. Job Search와 Workout의 런타임·CI는 각 서비스의 해시 잠금 파일을 사용한다. |

근거는 [기존 Workflows](../.github/workflows), [보안 검사 운영 가이드](../security/REMEDIATION.md), [시작 안내](../README.md#터널-시작과-업데이트)와 [런처 구현](../job-serch/mcp_server/start_mcp.py)에 있다.

## 검증 기준

명세에 영향받은 영역과 실제 명령, 환경, 예상 결과를 적는다. 격리된 환경과 합성 데이터를 사용하고 출력에서 민감정보를 제거한다. CI는 대상 커밋에서 실제 실행된 체크를 대조한다.

| 영향 범위 | 검사 명령 또는 대상 |
|---|---|
| Job Search MCP와 하네스 | 저장소 루트에서 `python -m unittest discover -s job-serch/mcp_server`, `python -m unittest discover -s job-serch/harness/tests`. 입력, 수집·순위와 상태를 바꾸면 [하네스 CI](../.github/workflows/job-serch-harness.yml)와 [MCP CI](../.github/workflows/job-search-mcp-test.yml)의 대상 테스트를 확인한다. |
| Workout MCP | `workout-mcp/`에서 `python -m pytest -q tests`. 격리 PostgreSQL이 필요한 검증은 전용 `WORKOUT_TEST_POSTGRES_DSN`으로 수행하고 브라우저 검증에는 Chromium을 준비한다. [개발 가이드](../workout-mcp/README.md#개발과-테스트) |
| Job Pipeline와 Job Motivation | 루트에서 `python -m unittest discover -s plugins/chatgpt-job-pipeline/skills/job-pipeline/tests`와 `python -m unittest discover -s plugins/tests`. 패키지 변경은 [ZIP 비교 절차](../.github/workflows/job-motivation.yml)도 적용한다. |
| 런처 | 루트에서 `bash -n start.sh`, `bash -n job-serch/start.sh`, `shellcheck start.sh job-serch/start.sh`, `python -m unittest discover -s job-serch/launcher_tests`. 준비된 격리 체크아웃에서는 `./start.sh --test`도 실행할 수 있다. |
| 보안과 문서 | 대상 커밋에서 `./scripts/security-check.sh` 또는 명세에 지정한 `--quick`, `--full`, `--history` 모드를 실행한다. 공개 판단에는 [심화 Workflow](../.github/workflows/public-release-audit.yml)를 확인한다. 문서 변경은 변경 범위, 링크, 검증 명령과 예제에 실데이터가 들어갔는지 점검한다. 실행한 도구와 범위를 실제 결과로 기록한다. |
