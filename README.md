# My Skills

개인 AI 에이전트용 스킬과 실행 하네스를 관리하는 저장소. AI의 비정형 판단과 Python의 결정적 실행·검증을 분리하여 채용공고 검색 및 지원서 작성 업무의 재현성을 높인다.

**Job Search MCP v11** · Mac 전용 입력 폴더와 검증된 Python 하네스 · [운영 가이드](job-serch/mcp_server/README.md) · [v10 설계와 검증](job-serch/PIPELINE-V10.md) · [수집 성능과 운영](job-serch/COLLECTOR-PERFORMANCE.md) · [v11 평가 오케스트레이터](job-serch/EVALUATION-V11.md)

## 이 저장소의 앱

| 앱 | 실행 위치 | 문서 |
| --- | --- | --- |
| Job Search MCP v11 | Mac 로컬 + OpenAI Secure MCP Tunnel | 이 문서 |
| 회사별 지원동기 | ChatGPT 웹 · 채용공고와 Notion 경험으로 자기소개서·이력서용 지원동기를 채팅 표에 작성 | [설치 및 사용법](plugins/chatgpt-job-motivation/README.md) · [설치용 ZIP](plugins/chatgpt-job-motivation.zip) |
| 운동 기록 앱 | Vercel (ChatGPT 앱 + 웹앱) · Neon · Clerk | [workout-mcp/README.md](workout-mcp/README.md) |

## 핵심 기능

- 사람인·잡코리아 등 채용공고 목록 HTML 추출 및 상세 수집, Notion 지원 이력 제외.
- 취업 기준과 프로젝트 경험에 근거한 AI 평가, 순위·근거 CSV 생성.
- 원본 Python 하네스의 단계별 실행, 입력·스크립트·산출물 SHA-256 검증.
- MCP 상태 머신, 통합 실행 도구, 지속 저장된 Run ID 기반 복구.
- 전용 입력 폴더 자동 탐색, 판정 묶음 저장, 실패한 Collect/Pack/Outputs의 제한적 재실행.

## 시스템 아키텍처

```mermaid
flowchart TD
    U["사용자: HTML 저장 및 플러그인 호출"] --> C["ChatGPT + Skill"]
    U --> I["Mac 전용 입력 폴더"]
    I --> R
    N["Notion: 지원 이력 / 취업 기준 / 프로젝트"] -->|"전체 view 우선 조회"| C
    C <-->|"MCP 호출 / 응답"| T["OpenAI Secure MCP Tunnel"]
    subgraph Local["MacBook: 로컬 실행 환경"]
        TC["tunnel-client"] <-->|stdio| S["MCP server.py: 23개 도구"]
        S --> R["runner.py: 상태 머신 / 단일 작업 큐"]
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

Python 3.10 이상, Git, 공식 [tunnel-client](https://github.com/openai/tunnel-client), 커스텀 MCP 등록 및 Notion 연결이 가능한 ChatGPT 환경이 필요하다. 터널 클라이언트는 OS·CPU에 맞는 공식 배포 파일을 사용한다.

```bash
git clone --no-recurse-submodules https://github.com/hos0ek71/my_skills.git ~/my_skills
cd ~/my_skills/job-serch
```

이미 `job-search` 프로필이 있으면 신규 터널 생성 단계를 건너뛰고 아래 이전 안내에 따라 기존 프로필의 stdio 명령 경로만 확인하거나 변경한다. 기존 프로필을 덮어쓰지 않는다. 새 터널은 [터널 관리](https://platform.openai.com/settings/organization/tunnels)에서 생성하고 [Runtime API Key 관리](https://platform.openai.com/settings/organization/api-keys)에서 해당 터널을 사용할 수 있는 키를 준비한다. 신규 설치의 프로필 main 채널은 `job-serch/.venv/bin/python`과 `job-serch/mcp_server/server.py`의 절대경로를 사용한다. [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

```bash
python3 -m venv .venv
tunnel-client init --sample sample_mcp_stdio_local --profile job-search \
  --tunnel-id '<your-tunnel-id>' \
  --mcp-command "$PWD/.venv/bin/python $PWD/mcp_server/server.py"
```

## 터널 시작과 업데이트

```bash
cd ~/my_skills/job-serch
./start.sh
```

| 옵션 | 동작 |
| --- | --- |
| 옵션 없음 | 깨끗한 `main`에서 `origin/main`을 확인하고 fast-forward한 뒤 실행한다. |
| `--no-update` | 깨끗한 현재 체크아웃에서 바로 실행한다. Git 네트워크 요청을 보내지 않는다. |
| `--check` | 필수 파일, 전용 입력 폴더, 기존 가상환경, 설치된 의존성과 프로필 등록을 검사한다. 키 조회, 설치, Git 업데이트와 터널 실행 없이 종료한다. |
| `--test` | 준비된 가상환경에서 임시 Run 디렉터리로 MCP 서버와 하네스 테스트를 실행한다. 원격 Git과 터널에 연결하거나 패키지를 설치하지 않는다. |
| `--help` | 사용법을 출력한다. |

유일한 실행 진입점은 `job-serch/start.sh`다. Git 확인과 업데이트는 저장소 루트에서 수행한다. 시작 모드는 필요한 경우에만 `job-serch/.venv`와 비공개 입력 폴더를 만든다. 기존 루트 가상환경은 사용하지 않으며 자동 삭제하지 않는다. 잘못된 환경이나 프로필 대상은 중단한다. pip 22.2 이상의 오프라인 dry-run으로 현재 패키지가 해시로 고정된 `requirements.txt`를 만족하는지 확인하고, 필요한 경우 같은 버전을 해시 검증과 함께 설치한다. Git 변경이나 미추적 파일이 있으면 `git status --short`로 확인한다. 기본 모드는 깨끗한 `main` 체크아웃을 사용하며, 로컬 커밋이 앞서거나 이력이 갈라져 있으면 중단한다.

기존 설치에서 전환하려면 진행 중인 Run을 확인하고 터널을 종료한다. 기존 체크아웃·프로필 및 로컬 설정을 백업한 뒤 위 clone 명령으로 `~/my_skills`에 새 체크아웃을 준비한다. `~/my_skills/job-serch`에서 `python3 -m venv .venv`로 환경을 새로 만든다. 기존 가상환경을 이동하지 않는다. 기존 `job-search` 프로필의 stdio 실행 명령만 새 Python·server.py 경로로 맞추고, 기존 터널 ID와 인증 설정을 유지한다. `./start.sh`의 doctor 및 준비 상태와 ChatGPT 읽기 전용 조회를 확인하기 전에는 백업을 지우지 않는다. 롤백할 때는 터널을 종료하고 원래 체크아웃 경로·프로필을 복원한다. 자동으로 프로필을 수정하거나 기존 환경을 삭제하지 않는다.

기본 데이터 폴더는 `~/.job-search-mcp`, 입력 폴더는 `~/Downloads/job-search-inputs`다. 기존 `JOB_SEARCH_DATA`·`JOB_SEARCH_INBOX` 설정은 그대로 적용된다. 같은 데이터 경로를 쓰는 서버나 하네스, 같은 프로필의 터널 또는 다른 터미널에서 이 스크립트가 이미 실행 중이면 중단한다. 터널은 포그라운드에서 실행한다. 연결을 유지해야 하는 Run의 상태를 확인한 뒤 Ctrl+C를 누르면 이 스크립트로 시작한 터널에 종료 신호가 전달된다.

터널 로그는 `--log.file=`로 파일 경로를 비워 Python 런처의 표준 출력·오류 마스킹 경로로 전달한다. 이전 버전에서 저장소 루트에 `stdout` 파일이 생겼다면 진행 중인 Run을 확인하고 터널을 Ctrl+C로 종료한 뒤 `lsof ~/my_skills/stdout`으로 열린 파일이 없는지 확인한다. 로그에 민감정보가 포함될 수 있으므로 Git에 추가하거나 공유하지 말고, 소유자만 접근 가능한 저장소 외부 폴더로 이동해 보존한다. Git 상태가 깨끗한지 확인하고 최신 main을 fast-forward한 뒤 다시 시작한다. 기존 로그를 자동 삭제하거나 Git 검사에서 제외하지 않는다.

키는 `CONTROL_PLANE_API_KEY`, macOS 키체인, 터미널의 숨김 입력 순으로 읽는다. 매번 입력하는 대신 키체인을 사용하려면 아래 명령을 한 번 실행한다. 끝의 `-w`가 비밀번호 입력을 요청한다. 명령줄에 키를 적을 필요가 없다. [Apple Keychain 안내](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains)

```bash
/usr/bin/security add-generic-password -U -s 'Job Search MCP Runtime' -a "$(id -un)" -w
```

`tunnel-client doctor`가 통과하면 터널을 시작한다. 실제 연결 준비 상태는 별도 터미널에서 `curl -fsS http://127.0.0.1:8080/readyz`로 확인한다. 다른 포트를 설정한 경우 시작 시 표시되는 주소를 사용한다. [ChatGPT 앱 설정](https://chatgpt.com/#settings/Connectors)에서 연결을 새로고침하고 `health_check`를 호출한다. `start.sh`는 기존 stdio 프로필용이며, OAuth와 Work Events를 사용하는 HTTP 실행은 [별도 Work 설정 절차](job-serch/mcp_server/README.md#work의-최초-설정)를 따른다.

## 매번 실행

최초 한 번 `mkdir -m 700 -p ~/Downloads/job-search-inputs`로 전용 폴더를 만든다. 다음부터 렌더링한 검색 결과 HTML을 이 폴더에 저장하고 ChatGPT에서 Job Search MCP와 채용공고 검색 스킬을 호출한다.

> 전용 폴더의 채용공고 HTML을 분석하고 지원순위와 평가근거를 만들어 줘.

스킬은 기본적으로 전용 폴더의 전체 HTML을 선택한다. 새 파일만 요청하면 완료 기록이 없는 입력으로 범위를 좁힌다. 선택 범위를 확인한 뒤, 필요한 경우 연결된 Notion 세 자료를 조회한 뒤 `begin_inbox_pipeline`을 호출한다. Python이 파일 검증, 스냅샷, 파싱, 중복 제거, 상세 수집과 CSV 생성을 담당한다. ChatGPT는 실제 자료를 읽고 판정을 제출한다. 계속 진행 중이면 이후 동일 Run을 재개한다. 결과 CSV는 Mac 작업 폴더에 생성되며, 채팅 파일 첨부는 클라이언트가 정확한 원본 바이트를 복원해 파일로 제공할 수 있을 때 사용한다.

v8 staged batch와 기존 ChatGPT 첨부도 사용할 수 있다. 설정, 전체 23개 도구 계약, 실패 시 처리 방법은 [MCP 운영 가이드](job-serch/mcp_server/README.md)를 참고한다.

## Work에서 이벤트로 이어서 실행

v10에서 도입한 Events는 인증된 Streamable HTTP 연결에 Work 이벤트 구독을 제공한다. 최초 OAuth 및 Secure MCP Tunnel 설정, 플러그인 새로고침과 Work 승인 절차는 [운영 가이드](job-serch/mcp_server/README.md#work의-최초-설정)를 참고한다. 일반 채팅에서도 평가 임대와 저장 도구를 사용한다. 이벤트로 시작되는 후속 실행에는 Work 구독이 필요하다. [이벤트 설계와 운영 검증 범위](job-serch/PIPELINE-V10.md)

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
    ├── input-report.json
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

바이트 재조립과 독립 해시 계산은 실제 성공했으나 사용자에게 파일을 첨부하는 단계까지 성공한 것은 아니다. 서버의 `server_terminal=true`는 사용자 전달 완료와 다르다. `partial`은 제한된 평가 결과이며 모든 공고를 검토했다는 뜻이 아니다. [CI 실행 내역](https://github.com/hos0ek71/my_skills/actions/workflows/job-search-mcp-test.yml)과 로컬 테스트 명령을 별도로 확인한다.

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

## 보안 검사

`./scripts/security-check.sh`로 추적 파일, 개인정보, Python 의존성, Actions 및 MCP 계약을 검사할 수 있다. 운영 설정 이전과 공개 전 확인 항목은 [보안 검사 가이드](security/REMEDIATION.md)와 [공개 체크리스트](security/PUBLIC_RELEASE_CHECKLIST.md)를 확인한다.

## AI 공통 개발 컨텍스트

두 환경 모두 [AGENTS.md](AGENTS.md)와 해당 작업의 승인된 명세에서 시작한다. 새 작업에는 [명세 양식](docs/tasks/TEMPLATE.md)을 사용한다. [요구사항](docs/REQUIREMENTS.md), [구조](docs/ARCHITECTURE.md), [기술 결정](docs/DECISIONS.md), [리뷰 기준](docs/REVIEW_POLICY.md)은 저장소에서 함께 관리한다.

- **Codex CLI**는 대상 체크아웃을 열고 작업 명세 경로와 확정 SHA를 전달한다. 저장소의 `AGENTS.md`와 대상 경로의 하위 지침을 적용한다. [Codex 저장소 지침](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- **ChatGPT 웹**에는 같은 기준·명세·검토 SHA를 전달하고 [웹 리뷰 요청 예시](docs/REVIEW_POLICY.md#chatgpt-웹에서-리뷰-시작)를 사용한다. 권한이나 버전 확인이 어려우면 검토 범위만 정제하여 전달한다.

완료 기준별 증거와 실행한 테스트는 [PR 양식](.github/pull_request_template.md)으로 공유한다. 이 절차는 기존 ChatGPT·Codex 사용 환경과 로컬·CI 검증을 사용한다.
