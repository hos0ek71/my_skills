# 채용공고 검색 · Job Search MCP

## 프로젝트 소개

여러 채용 사이트에서 저장한 검색 결과를 비교하고 지원 후보를 좁히는 도구다. 지원 이력으로 이미 지원한 회사를 걸러내고, 공고 본문과 Notion의 취업 기준·프로젝트 경험을 대조해 지원순위 CSV와 평가근거 CSV를 만든다.

## 핵심 기능

| 기능 | 구현 |
| --- | --- |
| 입력과 공고 수집 | 전용 폴더의 HTML 스냅샷, 지원 호스트의 첨부, 수동 준비한 입력을 받는다. 목록을 추출해 중복과 기존 지원을 걸러내고 공고 본문을 수집한다. |
| 근거 기반 평가 | ChatGPT에서 Notion과 검토 배치를 읽고 판정한다. Python 하네스가 준비된 전체 공고 ID와 판정 범위를 대조한다. 읽지 못한 공고는 제한 사항을 남긴다. |
| 상태·복구 | Run별 상태와 SQLite 평가 큐에 임대와 판정을 기록한다. 대시보드에서 진행률을 읽고, 저장한 판정을 바탕으로 재개할 수 있다. |
| 결과 검증 | 하네스가 단계별 실행과 파일 해시를 검사한다. 최종 순위·근거 CSV의 행 수, 바이트 길이, SHA-256을 확인하고 결과 상태를 기록한다. |

기술 스택은 Python 3.10+, MCP Python SDK, Starlette·Uvicorn, SQLite, macOS의 OpenAI Secure MCP Tunnel이다. Notion 조회는 ChatGPT 연결에서 수행한다. [스킬](SKILL.md) · [해시 고정 의존성](mcp_server/requirements.txt)

## 시스템 아키텍처

```mermaid
flowchart LR
    Input["저장한 HTML · 첨부 · 준비한 입력"] --> Server["Job Search MCP 서버"]
    Chat["ChatGPT · Work"] <-->|"stdio 터널 또는 OAuth HTTP"| Server
    Chat -->|"권한 있는 조회"| Notion["Notion의 지원 이력 · 평가 근거"]
    Server --> Runner["Runner · Run 상태"]
    Runner --> Harness["Python 하네스 · Build → Collect → Pack"]
    Harness --> Runner
    Runner <-->|"공고 배정 · 판정 저장"| Review[("Run별 SQLite 평가 큐")]
    Chat -->|"근거를 읽고 판정 제출"| Server
    Runner -->|"판정 완료"| Output["하네스 Outputs · 순위와 근거 CSV"]
    Runner --> Events[("구독 · 이벤트 상태")]
    Events -->|"승인된 Work 콜백"| Chat
```

서버는 입력과 실행 상태를 관리하고, 하네스는 원본 추출·수집·배치·출력 스크립트를 호출한다. ChatGPT는 승인된 Notion 자료와 실제 공고를 읽어 판정을 제출한다. Run에 저장된 판정이 검증되면 Outputs 단계에서 결과 두 파일을 확정한다. [하네스 검증 계약](harness/README.md) · [v11 평가 설계](EVALUATION-V11.md)

## 저장소 구성

```text
job-serch/
├── start.sh
├── SKILL.md
├── mcp_server/
│   ├── server.py
│   ├── start_mcp.py
│   ├── runner.py
│   ├── review_flow.py
│   ├── events.py
│   └── README.md
├── harness/
│   ├── run.py
│   └── tests/
├── launcher_tests/
├── html-job-list-to-csv/
├── compare-job-list-csv/
├── new-job-list-csv/
├── rank-companies/
├── jobplanet-ratings/
└── benchmarks/
```

| 경로 | 역할 |
| --- | --- |
| `start.sh`, `mcp_server/start_mcp.py` | macOS 런처. 환경과 잠금을 검사하고 stdio 터널을 시작한다. |
| `mcp_server/server.py`, `runner.py`, `review_flow.py`, `events.py` | MCP 도구와 위젯, Run 상태·복구, 평가 큐, 이벤트 구독·전달을 담당한다. |
| `harness/run.py`, `harness/tests/`, `launcher_tests/` | 단계와 산출물을 검증한다. 테스트는 하네스와 런처의 계약을 확인한다. |
| `html-job-list-to-csv/`, `compare-job-list-csv/`, `new-job-list-csv/` | 저장한 공고 목록에서 행을 추출하고, 목록을 비교하거나 지원 이력을 기준으로 걸러낸다. |
| `rank-companies/`, `jobplanet-ratings/`, `benchmarks/` | 본문 수집·평가 자료·출력을 담당한다. 검증한 순위권 회사의 잡플래닛 조회는 별도 단계이며 벤치마크는 합성 자료로 성능을 측정한다. |

| 문서 | 내용 |
| --- | --- |
| [MCP 운영 가이드](mcp_server/README.md) | 일상 실행, 도구 계약, 결과 다운로드, 실패 복구, ChatGPT Work 연결 |
| [로컬 하네스](harness/README.md) | Python CLI 실행과 단계별 검증 |
| [원격 실행](harness/REMOTE.md) | GitHub Actions를 사용하는 별도 실행 경로 |
| [ChatGPT 플러그인](../plugins/chatgpt-job-search/README.md) | 플러그인 패키징과 원클릭 실행 |
| [v11 평가 설계](EVALUATION-V11.md) · [v10 검증 기록](PIPELINE-V10.md) · [수집 성능](COLLECTOR-PERFORMANCE.md) | 평가 재개, Work 이벤트, 수집 성능과 검증 범위 |

ChatGPT용으로 옮긴 구성과 검증 범위는 [ChatGPT 호환성 점검](../CHATGPT_PORTING_REPORT.md)에 기록되어 있다.

<a name="최초-설치-macos"></a>

## 최초 설치

### macOS 설정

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

ChatGPT에 커스텀 MCP와 채용공고 검색 스킬을 연결한다. 서버의 비공개 Notion 설정에는 `applied`, `criteria`, `projects` 데이터 소스 UUID를 준비하고, 연결된 Notion에서 해당 소스의 읽기 권한을 확인한다. 서버 설정 파일은 `JOB_SEARCH_CONFIG_FILE`로 지정할 수 있으며 실행 계정만 접근할 수 있어야 한다. [서버 설정과 Notion 도구](mcp_server/README.md#원클릭-실행-화면) · [플러그인 설치 안내](../plugins/chatgpt-job-search/README.md)

<a name="터널-시작과-업데이트"></a>

## 터널 시작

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

`tunnel-client doctor`가 통과하면 터널을 시작한다. 실제 연결 준비 상태는 별도 터미널에서 `curl -fsS http://127.0.0.1:8080/readyz`로 확인한다. 다른 포트를 설정한 경우 시작 시 표시되는 주소를 사용한다. [ChatGPT 앱 설정](https://chatgpt.com/#settings/Connectors)에서 연결을 새로고침하고 `health_check`를 호출한다. `start.sh`는 기존 stdio 프로필용이며, OAuth와 Work Events를 사용하는 HTTP 실행은 [별도 Work 설정 절차](mcp_server/README.md#work의-최초-설정)를 따른다.

<a name="사용-방법"></a>

## 매번 실행

1. [터널을 시작](#터널-시작)하고 채용 사이트의 검색 결과를 HTML로 저장해 전용 폴더에 넣는다. 기본 입력 폴더는 `~/Downloads/job-search-inputs`다.
2. ChatGPT에서 Job Search MCP와 채용공고 검색 스킬을 선택한다. 실행 화면의 **전체 분석 시작**을 누르거나 아래 예시처럼 요청한다. 기본 범위는 현재 폴더 전체다. 완료된 입력을 제외하려면 증분 분석을 요청한다. [입력 범위 설정](mcp_server/README.md#매번-실행)
3. 진행 또는 복구 상태를 확인하고 Run의 `work/`에서 순위·근거 CSV를 연다. 채팅 다운로드를 사용할 때는 파일 검증과 실제 전달 여부를 확인한다. [복구 절차](mcp_server/README.md#상태와-복구) · [결과 다운로드](mcp_server/README.md#결과-파일)

> 전용 폴더의 채용공고를 분석하고 지원순위와 평가근거를 만들어 줘.

## Work 실행

지원되는 Work 호스트에서는 **별도 OAuth Streamable HTTP 연결**을 통해 이벤트로 평가를 이어갈 수 있다. 운영자가 OAuth 발행자, 리소스 URL, 사용 가능한 주체와 scope를 설정한다. 사용자는 Notion 데이터 소스 읽기 권한과 해당 Run의 Work 이벤트 구독·후속 실행 권한을 갖춰야 한다. [HTTP와 OAuth 최초 설정](mcp_server/README.md#work의-최초-설정)

1. 호스트에서 도구와 이벤트를 새로고침하고 `health_check`로 이벤트 전송과 평가 프로토콜을 확인한다.
2. 해당 Run의 `pipeline.review_ready`, `review.continuation_ready`를 승인하고 필요하면 `pipeline.completed`도 구독한다. 첫 평가와 후속 평가에서 같은 Notion 범위와 기준 지문을 사용한다.
3. 콜백과 후속 실행 권한을 확인할 수 없으면 일반 채팅에서 Run 상태를 조회하고 재개한다. 오프라인 CI는 인증·구독·콜백 계약을 확인했으며 실제 Work 자동 재개와 채팅 파일 수신은 운영 검증 항목이다. [Work 사용 절차](mcp_server/README.md#work에서-실행) · [이벤트 검증 범위](PIPELINE-V10.md#검증)

> 전용 폴더를 분석하고 검토가 준비되면 Work에서 판정을 이어가 줘. 완료되면 두 CSV의 다운로드 상태를 확인해 줘.

## 데이터 저장 구조

실행 데이터는 기본적으로 `~/.job-search-mcp/<run_id>/`에 저장한다. `JOB_SEARCH_DATA`로 저장 위치를 지정할 수 있다.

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

| 단계 | 데이터와 저장 위치 |
| --- | --- |
| 입력 | 전용 입력 폴더 또는 첨부·준비한 입력에서 만든 HTML 스냅샷, 지원 이력 배열 `applied.json`, Notion 조회 범위가 Run의 입력이 된다. |
| 중간 | `state.json`, `execution.log`, 수집 결과 `postings.jsonl`, 검토 배치, `manifest.json`으로 상태와 검증 근거를 확인한다. v11에서 Run별 `evaluation.sqlite`는 임대와 판정을, 데이터 루트의 `events.sqlite`는 구독과 전달 상태를 저장한다. |
| 결과 | `work/` 안의 지원순위·평가근거 CSV를 manifest의 경로·해시로 대조한다. 미처리 입력 또는 읽지 못한 공고가 있으면 `partial` 상태를 기록한다. |

## 검증 결과

구현 확인 기준은 `18f39d2d7c3b1e40fa58050ac2d792b632593f3f`다.

| 구분 | 확인 결과 |
| --- | --- |
| 기준 브랜치 CI | MCP 서버·런처·하네스와 추출·순위 계약 검사가 통과했다. [MCP 오프라인 검사](https://github.com/hos0ek71/my_skills/actions/runs/46829638153) · [하네스 계약 검사](https://github.com/hos0ek71/my_skills/actions/runs/46829638301) |
| 이번 로컬 검사 | `python3 -m unittest discover -s job-serch/harness/tests`로 기존 합성 하네스 테스트 13개가 통과했다. README 목차·링크·Mermaid 검사 기록은 작업 PR에서 확인할 수 있다. |
| 미검증 | 이 작업에서 실제 Mac 터널, 실공고·Notion을 쓰는 전체 실행, Work 자동 재개 및 호스트 파일 전달은 실행하지 않았다. 이전 측정은 해당 자료의 버전과 픽스처 범위를 따른다. [v11 로컬 측정](EVALUATION-V11.md#로컬-측정) · [수집 성능과 운영 관측](COLLECTOR-PERFORMANCE.md) · [ChatGPT 호환성 점검](../CHATGPT_PORTING_REPORT.md) |

## 보안 및 한계

- stdio는 전용 터널과 Mac 실행 계정의 권한을 경계로 사용한다. 입력과 Run 폴더를 비공개로 유지한다. 런처는 중복 실행을 막고 인증정보를 마스킹한다.
- OAuth HTTP는 구성된 발행자, audience, subject, scope와 토큰 검증을 적용한다. Work는 승인한 콜백과 구독에 한해 이벤트를 보낸다. 입력과 결과의 해시는 파일 무결성 확인에 사용한다. [Work 보안 설계](PIPELINE-V10.md#인증-보안과-진행률)
- 공고 본문은 평가 자료로 처리한다. 접근이 막혔거나 본문을 확인할 수 없는 공고의 근거와 결과 상태를 남긴다. 사이트별 수집 범위와 실제 채팅의 파일 제공은 실행 환경에 의존한다. [하네스 완료 기준](harness/README.md#completion-contract)
- 원격 실행은 승인된 입력으로 실행하는 별도 선택 경로다. 원본 HTML·Notion 자료와 실제 운영 설정은 저장소 밖에서 관리한다. [원격 실행 가이드](harness/REMOTE.md) · [저장소 보안 가이드](../security/REMEDIATION.md)

## 개발 로드맵

| 상태 | 내용 |
| --- | --- |
| 구현 완료 | 검증 하네스·전용 폴더 스냅샷, v11 평가 임대와 판정 저장, 읽기 전용 원클릭 실행 화면, 인증 HTTP 이벤트, macOS 터널 런처. [평가 설계](EVALUATION-V11.md) · [런처 작업 기록](../docs/tasks/job-search-launcher-logging.md) |
| 승인된 계획 | 기준 커밋에서 별도 승인된 후속 기능 계획을 확인하지 못했다. |
| 미확정 제안 | 사이트 확장이나 HTML 구조 복구 요구가 생기면 파서 분리 방식을 검토한다. Work의 실제 연속 실행과 채팅 다운로드 확인은 남은 운영 검증 항목이다. [v9 파서 검토](PIPELINE-V9.md) · [Work 검증 절차](EVALUATION-V11.md#work-연결과-확인) |
