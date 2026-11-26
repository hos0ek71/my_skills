# My Skills

개인 AI 에이전트용 스킬과 검증 가능한 실행 하네스를 관리하는 저장소. 채용공고 검색과 지원서 작성 업무를 분리하고, AI의 판단과 Python의 실행·검증을 연결한다.

## 저장소 구성

| 경로 | 역할 |
| --- | --- |
| `job-serch/` | 채용공고 HTML 추출, 지원 이력 제외, 상세 수집, 평가 및 CSV 생성 |
| `job-serch/harness/` | 단계 실행, SHA-256 검증, 매니페스트, 실패 복구 |
| `job-serch/mcp_server/` | ChatGPT와 로컬 Python 실행 환경을 연결하는 MCP 서버 |
| `resume-forme/` | 이력서·자기소개서 작성 및 검토 스킬 |
| `plugins/` | ChatGPT용 스킬 어댑터 |
| `.github/workflows/` | GitHub Actions 테스트 및 원격 실행 경로 |

## 아키텍처 — Job Search MCP

```mermaid
flowchart TD
    U[사용자: HTML 첨부] --> C[ChatGPT + Skill]
    N[Notion: 지원 이력 / 취업 기준 / 프로젝트] --> C
    C <-->|MCP 도구 호출 / 응답| T[OpenAI Secure MCP Tunnel]
    subgraph Local[MacBook - 로컬 실행 환경]
        TC[tunnel-client] <-->|stdio| S[MCP server.py]
        S --> R[runner.py - 단일 작업 큐]
        R --> H[harness/run.py]
        H --> B[Build: HTML 추출 / 지원 회사 제외]
        B --> F[Collect: 상세 공고 수집]
        F --> P[Pack: 검토 배치 생성]
        P --> V[매니페스트 및 SHA-256 검증]
        H --> O[Finalize: 순위 및 근거 CSV]
    end
    T <--> TC
    F <--> W[사람인 / 잡코리아 등 채용 사이트]
    V -->|검토 자료| R
    C -->|공고별 판정| T
    O -->|검증된 결과| R
```

ChatGPT는 Notion 조회와 공고별 판단을 담당하고, MCP 서버는 허용된 도구를 통해 원본 Python 하네스를 실행한다. 터널은 Mac에서 외부로 연결하므로 별도 공개 웹 서버를 직접 열 필요가 없다. Mac과 터널 프로세스가 실행 중이어야 한다. GitHub는 코드 관리와 CI를 담당하며, 로컬 MCP 경로에서는 사용자 HTML이나 Notion 데이터를 GitHub에 올리지 않는다.

### 실행 흐름

1. `health_check` → Python, 라이브러리, 필수 스크립트, 파일 호스트 설정 확인.
2. Notion 세 데이터 소스의 실제 조회 범위와 지원 회사 배열 확보 → `upload_inputs`로 HTML 전달 및 해시 기록.
3. `start_pipeline` → `build.py`(내부 `extract.py`) → `collect_postings.py` → `pack_batches.py`.
4. `get_run_status`가 `awaiting_judgments`이면 `get_review_batches`의 모든 페이지, 제목 선별 및 미수집 목록을 검토.
5. 모든 row_id에 근거 있는 판정을 작성 → `validate_judgments` → 오류 수정 및 재검증 → `finalize_pipeline` → `build_outputs.py` 및 검증.
6. `download_results`로 결과 목록과 base64 페이지를 회수하여 원본 바이트를 복원하고 SHA-256 일치 확인 후 전달.

### MCP 도구 13개

| 도구 | 역할 |
| --- | --- |
| `health_check` | 환경 및 의존성 진단 (실제 외부 접속 성공을 보장하지 않음) |
| `upload_inputs` | 첨부 HTML 및 지원 이력 저장 |
| `start_pipeline` | 하네스 실행 요청 |
| `get_run_status` | 검증 단계, 수집 집계, 실패 원인, 복구 가능 여부 |
| `get_execution_log` | 제한된 페이지 단위의 민감정보 마스킹 로그 |
| `resume_pipeline` | build/collect 검증 완료 후 실패한 pack만 복구 |
| `get_review_batches` | AI 검토용 배치 및 미판독 목록 조회 |
| `validate_judgments` | CSV 생성 전 실제 출력 규칙으로 판정별 오류 검증 |
| `finalize_pipeline` | 전체 판정 검증 및 CSV 생성, outputs 실패 시 수정 판정 재제출 |
| `download_results` | 최종 산출물 목록 및 바이트 페이지 반환 |

## 빠른 실행 (macOS)

### 이미 설치된 환경 — 매일 사용

기존 터널 프로필이 `job-search`, 체크아웃이 `~/job-search-mcp`인 경우:

```zsh
cd ~/job-search-mcp
# 기존 터널이 실행 중이면 먼저 Ctrl+C로 종료
git pull --ff-only
# 새 터미널에서 환경변수가 없다면 키를 숨겨 입력
if [[ -z "$CONTROL_PLANE_API_KEY" ]]; then
  read -rs 'CONTROL_PLANE_API_KEY?Runtime API Key: '
  export CONTROL_PLANE_API_KEY
  echo
fi
# 최초 확인한 신뢰 가능한 정확한 호스트로 교체 (와일드카드 금지)
export JOB_SEARCH_FILE_HOSTS='<verified-file-host>'
tunnel-client run --profile job-search
```

다른 터미널에서 `curl -fsS http://127.0.0.1:8080/readyz`로 준비 상태를 확인한다. ChatGPT에서 Job Search MCP를 선택하고 HTML을 첨부한 뒤 다음과 같이 요청한다.

> 첨부한 HTML을 Job Search MCP와 채용공고 검색 스킬로 처리해 줘. Notion 지원 이력·취업 기준·프로젝트를 실제 조회하고, 하네스 검증을 통과한 공고만 근거와 함께 평가해. 모든 결과 CSV를 다운로드하고 SHA-256 검증 후 제공해 줘. 실패 시 실제 로그와 단계 상태를 알려줘.

### 최초 설치

Python 3.10 이상, Git, 공식 [tunnel-client](https://github.com/openai/tunnel-client), 저장소 읽기 권한, 커스텀 MCP를 등록할 수 있는 ChatGPT 환경, Notion 연결이 필요하다. 터널 클라이언트는 OS/CPU에 맞는 공식 릴리스의 체크섬을 검증한 후 설치한다.

```bash
git clone --no-recurse-submodules https://github.com/hos0ek71/my_skiils.git ~/job-search-mcp
cd ~/job-search-mcp
python3 -m venv .venv
.venv/bin/python -m pip install -r job-serch/mcp_server/requirements.txt
.venv/bin/python -m unittest discover -s job-serch/mcp_server -v
.venv/bin/python -m unittest discover -s job-serch/harness/tests -v
```

[터널 관리](https://platform.openai.com/settings/organization/tunnels)에서 전용 터널을 생성하고, [Runtime API Key 관리](https://platform.openai.com/settings/organization/api-keys)에서 필요한 터널 권한의 키를 준비한다. 계정별 접근 권한은 직접 확인한다.

```zsh
# 실제 본인의 터널 ID로 교체
tunnel-client init --sample sample_mcp_stdio_local --profile job-search \
  --tunnel-id '<your-tunnel-id>' \
  --mcp-command "$HOME/job-search-mcp/.venv/bin/python $HOME/job-search-mcp/job-serch/mcp_server/server.py"
read -rs 'CONTROL_PLANE_API_KEY?Runtime API Key: '
export CONTROL_PLANE_API_KEY
echo
tunnel-client doctor --profile job-search
tunnel-client run --profile job-search
```

터널 실행 중 [ChatGPT 앱 설정](https://chatgpt.com/#settings/Connectors)에서 해당 터널을 선택해 앱을 등록하고 도구 13개를 확인한다. 테스트용 HTML로 파일 호스트를 확인한 후 신뢰할 수 있는 정확한 호스트만 `JOB_SEARCH_FILE_HOSTS`에 지정해 터널을 재시작한다. API Key, 서명된 URL, 실제 Notion 데이터는 README나 Git에 기록하지 않는다.

## 장애 진단 및 복구

| 증상 | 조치 |
| --- | --- |
| 새 도구가 표시되지 않음 | 터널 실행 확인 → 앱 도구 새로고침 → 새 채팅에서 다시 확인 |
| `FILE_HOST_NOT_APPROVED` | 반환된 호스트를 검증하고 정확한 호스트만 허용 후 재시작 |
| `INVALID_NOTION_SCOPE` | 실제 조회 건수로 `지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N` 구성 |
| 하네스 실패 | `get_run_status`와 `get_execution_log` 조회 |
| `can_repair_pack: true` | 동일 Run ID로 `resume_pipeline` 호출 |
| `can_retry_finalize: true` | 판정 수정 → `validate_judgments` → 동일 Run ID로 `finalize_pipeline` 재호출 |
| Notion 조회 제한 | 전체 행을 포함하는 저장된 view 우선 조회, 실제 행 수 확인 |

복구는 build·collect가 검증 완료되고 pack만 실패한 경우에 한한다. 기존 입력과 상위 단계 산출물 및 변경되지 않아야 하는 스크립트의 해시를 확인한다. 복구 중 동일 데이터 디렉터리에 두 실행 프로세스를 띄우지 않는다.

## 보안 및 검증 범위

- 단일 사용자 프로토타입이며 별도 멀티테넌트 인증 기능은 없다. 신뢰할 수 있는 터널/인증 경계, 최소 권한, 외부 통신 제한이 필요하다.
- 업로드는 HTTPS 정확한 호스트 허용 목록, 파일 크기 제한, 리디렉션 차단을 적용한다. 로컬 저장 위치 기본값은 `~/.job-search-mcp`이다.
- 미판독 공고는 근거 없이 점수화하지 않는다. `complete`, `partial`, `failed`를 구분하고 최종 결과 해시를 검증한다.
- 실제 통합 시험에서 HTML 1개 전송, Notion 조회, 공고 18건 추출·수집까지 확인했다. 당시 pack 검증 실패로 최종 CSV는 생성되지 않았다. 배치 수정 및 복구 기능은 구현됐지만 전체 복구와 CSV 회수 성공은 별도 검증이 필요하다.

## 상세 문서

- [MCP 설치·운영·보안](job-serch/mcp_server/README.md)
- [Python 하네스 CLI 및 검증 계약](job-serch/harness/README.md)
- [GitHub Actions 원격 실행 경로](job-serch/harness/REMOTE.md)
- [ChatGPT 호환성 점검](CHATGPT_PORTING_REPORT.md)
- [ChatGPT 채용공고 검색 스킬](plugins/chatgpt-job-search/skills/job-search/SKILL.md)
- [OpenAI Secure MCP Tunnels](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

### Finalize 복구 (v4)
출력 스크립트의 기존 규칙을 변경하지 않고 사전 검증한다. 오류는 row_id, field, message로 반환한다. 검증된 build/collect/pack 및 입력 해시가 일치하면 실패한 outputs만 수정 판정으로 재실행할 수 있다. 기존 판정은 해시 이름의 파일로 보존한다. 실제 통합 실행 검증은 별도 필요하다.

## Workflow v5
- `begin_pipeline`: authorized HTML upload + queue start in one call, returns durable run ID.
- `advance_pipeline`: state-driven continuation, bounded wait (0–10 seconds), pack repair, validation and finalization of supplied judgments, or result metadata.
- `list_runs`: recover persisted IDs by filename/status after a chat interruption.
- `workflow.next_action`: advance_pipeline / review_and_submit_judgments / download_and_verify / inspect_execution_log.
- AI must read Notion and review actual posting evidence. The server cannot force ChatGPT to make another tool call or verify delivery on its behalf. A completed server run is not a delivered file; verify downloaded bytes locally against SHA256 before claiming delivery. Restarting the local worker during execution is still fail-closed; chat interruption alone does not stop a running worker. Old individual tools remain available.
