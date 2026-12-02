# 채용공고 검색 · Job Search MCP

저장한 채용공고 목록 HTML에서 공고를 추출하고 상세 내용을 수집한다. 연결된 Notion의 지원 이력으로 이미 지원한 회사를 걸러내고, 취업 기준과 프로젝트 경험을 근거로 공고를 평가해 지원순위 CSV와 평가근거 CSV를 만든다.

## 사용 방법

1. [macOS 최초 설치](#최초-설치-macos)를 마치고 [`start.sh`로 터널을 시작](#터널-시작과-업데이트)한다.
2. 채용 사이트의 검색 결과를 HTML로 저장해 전용 입력 폴더에 넣는다. 기본 폴더는 `~/Downloads/job-search-inputs`다.
3. ChatGPT에서 Job Search MCP와 채용공고 검색 스킬을 선택하고 “전용 폴더의 채용공고를 분석하고 지원순위와 평가근거를 만들어 줘”라고 요청한다. [입력 범위 설정](mcp_server/README.md#매번-실행) · [결과 다운로드](mcp_server/README.md#결과-파일)

| 문서 | 내용 |
| --- | --- |
| [MCP 운영 가이드](mcp_server/README.md) | 일상 실행, 도구 계약, 결과 다운로드, 실패 복구, ChatGPT Work 연결 |
| [로컬 하네스](harness/README.md) | Python CLI 실행과 단계별 검증 |
| [원격 실행](harness/REMOTE.md) | GitHub Actions를 사용하는 별도 실행 경로 |
| [ChatGPT 플러그인](../plugins/chatgpt-job-search/README.md) | 플러그인 패키징과 원클릭 실행 |
| [v11 평가 설계](EVALUATION-V11.md) · [v10 검증 기록](PIPELINE-V10.md) · [수집 성능](COLLECTOR-PERFORMANCE.md) | 평가 재개, Work 이벤트, 수집 성능과 검증 범위 |

ChatGPT용으로 옮긴 구성과 검증 범위는 [ChatGPT 호환성 점검](../CHATGPT_PORTING_REPORT.md)에 기록되어 있다.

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

`tunnel-client doctor`가 통과하면 터널을 시작한다. 실제 연결 준비 상태는 별도 터미널에서 `curl -fsS http://127.0.0.1:8080/readyz`로 확인한다. 다른 포트를 설정한 경우 시작 시 표시되는 주소를 사용한다. [ChatGPT 앱 설정](https://chatgpt.com/#settings/Connectors)에서 연결을 새로고침하고 `health_check`를 호출한다. `start.sh`는 기존 stdio 프로필용이며, OAuth와 Work Events를 사용하는 HTTP 실행은 [별도 Work 설정 절차](mcp_server/README.md#work의-최초-설정)를 따른다.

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
