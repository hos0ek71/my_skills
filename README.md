# My Skills

개인 AI 에이전트용 스킬과 실행 하네스를 관리하는 저장소. AI의 비정형 판단과 Python의 결정적 실행·검증을 분리하여 채용공고 검색 및 지원서 작성 업무의 재현성을 높인다.

**Job Search MCP v5** · 단일 사용자 로컬 프로토타입 · 2026-11-26 통합 복구 검증 완료 (신규 실행 및 파일 첨부 검증은 남아 있음)

## 이 저장소의 앱

| 앱 | 실행 위치 | 문서 |
| --- | --- | --- |
| Job Search MCP v5 | Mac 로컬 + OpenAI Secure MCP Tunnel | 이 문서 |
| 운동 기록 앱 | Vercel (ChatGPT 앱 + 웹앱) · Neon · Clerk | [workout-mcp/README.md](workout-mcp/README.md) |

아래 내용은 Job Search MCP v5 기준이다.

## 핵심 기능

- 사람인·잡코리아 등 채용공고 목록 HTML 추출 및 상세 수집, Notion 지원 이력 제외.
- 취업 기준과 프로젝트 경험에 근거한 AI 평가, 순위·근거 CSV 생성.
- 원본 Python 하네스의 단계별 실행, 입력·스크립트·산출물 SHA-256 검증.
- MCP 상태 머신, 통합 실행 도구, 지속 저장된 Run ID 기반 복구.
- 판정 사전 검증 및 실패한 Pack/Finalize의 제한적 재실행.

## 시스템 아키텍처

```mermaid
flowchart TD
    U["사용자: HTML 첨부"] --> C["ChatGPT + Skill"]
    N["Notion: 지원 이력 / 취업 기준 / 프로젝트"] -->|"전체 view 우선 조회"| C
    C <-->|"MCP 호출 / 응답"| T["OpenAI Secure MCP Tunnel"]
    subgraph Local["MacBook: 로컬 실행 환경"]
        TC["tunnel-client"] <-->|stdio| S["MCP server.py: 13개 도구"]
        S --> R["runner.py: v5 상태 머신 / 단일 작업 큐"]
        R --> H["Python harness/run.py"]
        H --> B["Build: HTML 추출 / 지원 이력 제외"]
        B --> F["Collect: 상세 공고 수집"]
        F --> P["Pack: 검토 배치"]
        P --> D["Persistent Run Storage"]
        H --> V["Validate: 판정 검증"]
        V --> O["Finalize: 순위 / 근거 CSV"]
        O --> D
        D <-->|"검토 자료 / 상태 / 검증된 결과"| R
    end
    T <--> TC
    F <--> W["채용 사이트"]
    C -->|"실제 근거 기반 판정"| T
    C --> Q["바이트 재조립 / SHA-256 / 행 수 검증"]
    Q --> U
    G["GitHub: 코드 / CI"] -.-> H
```

ChatGPT가 Notion 조회와 공고별 판단을 담당하며, MCP 서버는 정해진 Python 실행 및 검증을 담당한다. 로컬 MCP 경로에서 원본 HTML·Notion 데이터를 GitHub에 업로드하지 않는다. Mac과 터널이 실행 중이어야 하며, 서버는 ChatGPT의 다음 도구 호출을 강제할 수 없다.

## 저장소 구성

| 경로 | 역할 |
| --- | --- |
| `job-serch/` | HTML 추출, 목록 필터링, 상세 수집, 평가·CSV 생성 스킬 |
| `job-serch/harness/` | 실행 순서, 매니페스트, 해시 및 결과 검증 |
| `job-serch/mcp_server/` | MCP 서버, 상태 머신, 작업 큐, 테스트 |
| `resume-forme/` | 이력서·자기소개서 작성 및 검토 스킬 |
| `workout-mcp/` | 운동 기록 ChatGPT 앱·웹앱 (Vercel · Neon · Clerk). [문서](workout-mcp/README.md) |
| `plugins/` | ChatGPT용 스킬 어댑터 |
| `.github/workflows/` | 오프라인 테스트 및 원격 실행 경로 |

기술 스택: Python 3.10+ (MCP SDK, uvicorn, Starlette), MCP stdio/Streamable HTTP, OpenAI Secure MCP Tunnel, Notion connector, JSON/JSONL/CSV, GitHub Actions. 실제 설치 의존성은 [requirements.txt](job-serch/mcp_server/requirements.txt)를 참조한다. 버전 범위가 지정되어 있으며 잠금 파일 기반 재현 설치는 아직 제공하지 않는다.

## 최초 설치 (macOS)

Python 3.10 이상, Git, 저장소 읽기 권한, 공식 [tunnel-client](https://github.com/openai/tunnel-client), 커스텀 MCP 등록 및 Notion 연결이 가능한 ChatGPT 환경이 필요하다. 터널 클라이언트는 OS/CPU에 맞는 공식 배포 파일의 체크섬을 확인한 후 설치한다.

```bash
git clone --no-recurse-submodules https://github.com/hos0ek71/my_skiils.git ~/job-search-mcp
cd ~/job-search-mcp
python3 -m venv .venv
.venv/bin/python -m pip install -r job-serch/mcp_server/requirements.txt
.venv/bin/python -m unittest discover -s job-serch/mcp_server -v
.venv/bin/python -m unittest discover -s job-serch/harness/tests -v
```

[터널 관리](https://platform.openai.com/settings/organization/tunnels)에서 전용 터널을 생성하고 [Runtime API Key 관리](https://platform.openai.com/settings/organization/api-keys)에서 필요한 최소 권한의 키를 준비한다. 실제 계정 접근 정책을 확인한다.

```zsh
tunnel-client init --sample sample_mcp_stdio_local --profile job-search \
  --tunnel-id '<your-tunnel-id>' \
  --mcp-command "$HOME/job-search-mcp/.venv/bin/python $HOME/job-search-mcp/job-serch/mcp_server/server.py"
read -rs 'CONTROL_PLANE_API_KEY?Runtime API Key: '
export CONTROL_PLANE_API_KEY
echo
tunnel-client doctor --profile job-search
tunnel-client run --profile job-search
```

[ChatGPT 앱 설정](https://chatgpt.com/#settings/Connectors)에서 터널을 등록하고 도구 14개를 확인한다. 무해한 테스트 HTML로 파일 전송을 검증한다. v6부터 기본 ChatGPT 파일 호스트 정책을 사용하며 `JOB_SEARCH_FILE_HOSTS`는 검증된 정확한 호스트로 기본 정책을 대체할 때만 설정한다. v7은 실제 첨부 전달에서 관찰된 Azure 계정 한 개를 정확한 호스트로 추가하며 Azure 전체 또는 접두사 패턴은 허용하지 않는다. 기존 수동 설정이 있다면 제거하고 터널을 재시작한다. API 키·서명된 URL·실제 Notion 데이터를 Git에 기록하지 않는다.

## 빠른 실행 / 업데이트

실행 중인 작업이 없는지 확인한 후 기존 터널을 Ctrl+C로 종료한다. 체크아웃이 다른 브랜치라면 아래 fast-forward 업데이트는 실패할 수 있다. 강제 초기화하지 말고 로컬 변경과 브랜치를 먼저 확인한다.

```zsh
cd ~/job-search-mcp
git fetch origin main
git merge --ff-only origin/main
# 업데이트 후 테스트 (둘 다 통과한 경우에만 재시작)
.venv/bin/python -m unittest discover -s job-serch/mcp_server -v
.venv/bin/python -m unittest discover -s job-serch/harness/tests -v
```

```zsh
if [[ -z "$CONTROL_PLANE_API_KEY" ]]; then
  read -rs 'CONTROL_PLANE_API_KEY?Runtime API Key: '
  export CONTROL_PLANE_API_KEY
  echo
fi
unset JOB_SEARCH_FILE_HOSTS
tunnel-client run --profile job-search
```

다른 터미널에서 `curl -fsS http://127.0.0.1:8080/readyz`로 준비 상태를 확인한다. 앱의 도구 목록을 새로고침하고 별도 설치한 스킬도 최신 버전으로 갱신한다. ChatGPT에서 `diagnostics_version: 8`, `file_host_policy_version: 2`, `file_host_policy: chatgpt-default` 및 도구 14개 인식을 확인한다.

## 로컬 HTML 직접 전달 (v8, 권장)

맥북에 이미 저장한 HTML은 ChatGPT에 다시 업로드할 필요가 없다. 터널 실행 후 별도 터미널에서 저장소 루트 기준으로 `.venv/bin/python job-serch/mcp_server/stage_inputs.py ~/Downloads/job-html/*.html` 실행(경로는 실제 파일 위치로 변경). 출력된 batch_id를 ChatGPT에 전달하고 job-search-mcp로 실행 요청한다. 새 도구 begin_local_pipeline은 등록된 batch ID만 받으며 임의 URL/파일 경로를 받지 않는다. 동일한 JOB_SEARCH_DATA를 사용해야 한다. 상세 정책 및 만료 정리는 [MCP 운영 가이드](job-serch/mcp_server/README.md)를 참고한다. 기존 첨부 경로는 허용 목록을 유지한다.

## 전체 실행 흐름 (v5 이후 공통)

1. Job Search MCP/스킬 호출과 현재 채팅의 HTML 첨부를 전체 실행 요청으로 해석한다. 상태 점검만 명시한 경우에만 health_check로 종료한다.
2. Notion의 지원 목록·취업 기준·프로젝트 데이터베이스를 조회한다. 필터 없는 전체 view를 우선 사용하고 페이지네이션을 완료한다. 지원 회사 배열과 실제 조회 범위(지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N)를 전달한다.
3. `begin_pipeline`으로 첨부 파일 업로드와 Build → Collect → Pack 실행을 요청한다. Run ID를 기록한다.
4. `advance_pipeline`의 next_action에 따라 진행 상태를 조회하거나 검토 배치를 모두 읽는다.
5. 모든 row_id의 실제 근거 기반 판정을 작성하여 `advance_pipeline`에 제출한다. 서버는 사전 검증을 실행하고 오류가 없을 때 Finalize를 요청한다. 오류가 있다면 근거를 대조하여 수정 후 재제출한다(스킬 지침상 최대 3회).
6. `download_results`로 CSV 2개와 manifest의 전체 base64 페이지를 회수한다. 바이트 수·SHA-256·CSV 행 수를 확인한 뒤 실제 파일로 전달한다.

예시 요청:

> 첨부한 HTML을 Job Search MCP와 채용공고 검색 스킬로 처리해 줘. Notion 전체 조회, 공고별 실제 근거 평가, 최종 CSV 및 SHA-256 검증까지 진행해. 실패하면 실제 오류와 Run ID를 알려줘.

## MCP 도구 13개

| 도구 | 역할 |
| --- | --- |
| `begin_pipeline` | 업로드 + 실행 요청 통합 |
| `advance_pipeline` | 상태 기반 실행·대기·복구·판정 제출·결과 목록 |
| `list_runs` | 기존 Run ID 및 파일명·상태 조회 |
| `health_check` | 환경·의존성·파일 호스트 설정 진단 |
| `upload_inputs` | 첨부 HTML·지원 목록 저장 |
| `start_pipeline` | 원본 하네스 실행 요청 |
| `get_run_status` | 단계별 검증 상태 및 다음 행동 조회 |
| `get_execution_log` | 제한된 페이지 단위 마스킹 로그 |
| `resume_pipeline` | 검증된 Build/Collect 이후 실패한 Pack 복구 |
| `get_review_batches` | 검토 배치 및 미판독 목록 조회 |
| `validate_judgments` | 실제 출력 규칙에 따른 판정 사전 검증 |
| `finalize_pipeline` | 판정 검증 후 CSV 생성 또는 실패한 Outputs 재시도 |
| `download_results` | 검증된 결과 목록·바이트 페이지 반환 |

기존 개별 도구는 유지하며 v5에서는 통합 도구를 우선 사용한다.

## 상태 머신 및 실패 복구

| 상태/조건 | 다음 행동 |
| --- | --- |
| uploaded / queued / running | `advance_pipeline` (호출당 대기 최대 10초) |
| awaiting_judgments | 검토 배치 조회 후 판정 제출 |
| failed + can_repair_pack | `advance_pipeline` 또는 `resume_pipeline` |
| failed + can_retry_finalize | 판정 수정 후 동일 Run ID로 제출 |
| complete / partial | 다운로드 및 검증 |
| 복구 불가 failed | 실제 로그 확인 및 차단 원인 보고 |

채팅이 끊겼다면 `list_runs`로 작업을 식별하고 같은 Run ID로 재개한다. Pack 복구는 Build/Collect 검증 및 입력·상위 산출물·비변경 스크립트 해시 일치를 요구한다. Finalize 복구는 Build/Collect/Pack 검증과 해시 일치를 요구한다. 실행 중 로컬 프로세스가 종료된 경우 자동 복구가 보장되지 않는다. 동일 데이터 디렉터리에 여러 서버 프로세스를 실행하지 않는다.

## 데이터 저장 구조

기본 경로: `~/.job-search-mcp/<run_id>/` (JOB_SEARCH_DATA로 변경 가능).

```text
<run_id>/
├── page-001.html
├── applied.json
├── state.json
├── judgments.json
├── judgments-<sha256>.json   # 이전 판정이 있을 때
├── execution.log
└── work/
    ├── 채용공고.csv
    ├── postings.jsonl
    ├── companies.jsonl
    ├── summary.json
    ├── nonit_titles.md
    ├── unavailable.md
    ├── batches/
    ├── manifest.json
    ├── 순위_채용공고_<date>.csv
    └── 근거_채용공고_<date>.csv
```

실행 단계에 따라 일부 파일은 아직 존재하지 않을 수 있다. 최종 파일은 manifest의 실제 경로를 따른다. 기본 한도는 HTML 1–30개, 파일당 12 MiB, 총 64 MiB, 저장된 Run 20개다. 자동 만료는 없으므로 작업 종료 후 운영자가 필요에 따라 안전하게 정리한다.

## 테스트 및 실제 검증 결과

2026-11-26의 실제 MCP 호출 기준: 기존 HTML 1개로 생성한 18건의 공고 수집 결과를 v5에서 재사용했다.

| 검증 항목 | 결과 |
| --- | --- |
| diagnostics v5 / 도구 13개 | 확인 |
| Notion 전체 view 조회 | 확인 (지원 목록 45, 기준 26, 프로젝트 4; 당시 스냅샷) |
| 기존 Run ID 검색 및 상태 기반 재개 | 성공 |
| 판정 사전 검증 | 18건, 오류 0 |
| Finalize 실패 복구 | 성공, 종료 코드 0 |
| 하네스 Build/Collect/Pack/Outputs | 4/4 검증 |
| 순위 CSV | 18행, 16,438 bytes, SHA-256 일치 |
| 근거 CSV | 234행, 57,693 bytes, SHA-256 일치 |
| Manifest | 11,125 bytes, SHA-256 일치 |
| 최종 상태 | partial (이미지 전용 공고 3건 미판독) |
| v5 신규 begin_pipeline 전체 실행 | 미검증 |
| 최신 GitHub Actions 전체 테스트 통과 | 미확인 |
| ChatGPT 내 실제 다운로드용 파일 첨부 | 미완료 |

바이트 재조립과 독립 해시 계산은 실제 성공했으나 사용자에게 파일을 첨부하는 단계까지 성공한 것은 아니다. 서버의 `server_terminal=true`는 사용자 전달 완료와 다르다. `partial`은 제한된 평가 결과이며 모든 공고를 검토했다는 뜻이 아니다. [CI 실행 내역](https://github.com/hos0ek71/my_skiils/actions/workflows/job-search-mcp-test.yml)과 로컬 테스트 명령을 별도로 확인한다.

## 보안 및 알려진 한계

**단일 사용자용 프로토타입이며 운영 수준 보안 인증이나 침투 테스트를 완료하지 않았다.**

| 항목 | 현재 상태 |
| --- | --- |
| Secure MCP Tunnel / HTTPS | 적용된 통합 경로; 실제 권한 설정은 운영자 확인 필요 |
| 업로드 호스트 허용 목록·사설 IP 검사·리디렉션 차단 | 적용; DNS 재해석 방지와 전체 수집 경로 방어는 별도 필요 |
| 임의 쉘 명령 제한 / 입력·출력 해시 검증 | 적용 |
| 로컬 실행 격리 | 미구현; 사용자 권한으로 실행 |
| 서버 자체 인증·작업별 인가 | 미구현; 신뢰된 터널 경계에 의존 |
| 프롬프트 인젝션 | 공고를 비신뢰 데이터로 처리하는 지침 수준; 강제 도구 격리 없음 |
| 데이터 자동 만료·요청 크기/호출률 제한 | 일부 파일·Run 한도만 적용; 추가 필요 |
| 의존성 취약점 검사·침투 테스트 | 미검증 |

공개 노출 금지, 최소 권한의 전용 터널, 개인 파일·인증정보와 실행 환경 격리, 외부 통신 제한을 권장한다. HTML에 포함된 개인정보를 검토하고 허가된 데이터만 전송한다. SHA-256은 바이트 무결성을 검사할 뿐 악성 콘텐츠나 AI 판단의 정확성을 보증하지 않는다.

## 개발 로드맵

- v2: 파일 객체 검증, 허용 호스트 및 업로드 오류 진단.
- v3: 실행 로그·단계 상태, Pack 누락 복구.
- v4: 판정 사전 검증, 상세 오류, Finalize 재시도, Notion view 우선 조회.
- v5: 통합 도구, 상태 머신, Run ID 복원, 실제 기존 작업 복구 및 바이트 검증.
- 다음 계획 (미구현): 실행 환경 격리, 전체 네트워크 요청 보안 정책, 접근 권한 강화, 데이터 만료·자원 제한, 보안 회귀 테스트 및 의존성 감사. 신규 전체 실행과 파일 전달 검증도 남아 있다.

## 상세 문서

- [MCP 운영·복구·보안](job-serch/mcp_server/README.md)
- [하네스 CLI 및 검증 계약](job-serch/harness/README.md)
- [GitHub Actions 원격 실행](job-serch/harness/REMOTE.md)
- [ChatGPT 호환성 점검](CHATGPT_PORTING_REPORT.md)
- [ChatGPT 채용공고 검색 스킬](plugins/chatgpt-job-search/skills/job-search/SKILL.md)
- [OpenAI Secure MCP Tunnels](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
