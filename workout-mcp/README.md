# 운동 기록 MCP App

한국어 운동 기록 플러그인의 고정 UI 및 실행 하네스 프로토타입. 기존 `workout-manager` / `workout-tracker`와 원본 Drive 파일은 변경하지 않는다. 이 저장소는 ChatGPT 내부에서 표시될 MCP Apps HTML 리소스와 서버 코드를 제공한다. 현재 운영 경로는 Vercel(FastAPI) + Neon PostgreSQL + OAuth(Clerk) 로그인이다. 기존 Drive 기록은 2026-11-28에 Neon으로 이관했고, Drive 원본은 읽기 전용 보관본으로 남긴다.

## 1. Mac에서 로컬 테스트

`my_skiils` 저장소에서 다음 명령을 실행한다. 운동 데이터는 Git 체크아웃 외부에 저장한다.

```sh
cd workout-mcp
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export WORKOUT_DATA_DIR="$HOME/Library/Application Support/workout-mcp/demo"
python -m backend.preview
```

브라우저에서 `http://127.0.0.1:8787`을 연다. 여섯 개 루틴과 초안 저장을 확인할 수 있다. 서버는 `WORKOUT_DATA_DIR`에 합성 운동 파일 `demo.xlsm`과 초안 DB `drafts.sqlite3`를 만든다. 합성 파일은 앱 검증에 필요한 최소 OOXML 구조만 갖춘다. 원본 사본을 써서 검증할 때는 별도 데이터 폴더에 실제 복사본을 두고 `WORKOUT_TEST_SOURCE`로 지정한다.

## 2. MCP 서버 시작 및 개발 연결

```sh
python -m pip install -r requirements.txt
python -m backend.mcp_server
```

다른 터미널에서 같은 가상 환경과 `WORKOUT_DATA_DIR`를 설정한다. 엔드포인트는 `http://127.0.0.1:8788/mcp`다. MCP Inspector에서 `tools/list`, `resources/read`, `open_workout`을 확인한다. ChatGPT의 Plugins에서 커스텀 MCP를 추가할 수 있는 계정이라면 운동 기록 전용 Secure MCP Tunnel을 설정하고 합성 데이터로 연결한다. 기존 채용공고 터널은 별도 프로필로 운영한다. 맥에서는 운동 기록 서버와 터널 클라이언트가 실행 중이어야 한다.

- `open_workout`는 고정 화면을 여는 모델 진입점이다. 선택적으로 `routine`을 받는다. 루틴 ID 예시는 `PUSH A`, `PULL B`다.
- `get_routine`, `get_draft`, `save_draft`, `prepare_save`, `commit_save`는 위젯이 호출한다. 이 도구들은 구조화된 데이터만 반환하므로 초안을 편집할 때 위젯을 다시 띄울 필요가 없다.
- HTML: `ui://workout/v1.html`, MIME `text/html;profile=mcp-app`.
- MCP Apps 표준 JSON-RPC bridge: `ui/initialize`, `ui/notifications/initialized`, `ui/notifications/tool-result`, `tools/call`.
- MCP 클라이언트 테스트에서 구조화된 응답, 화면 리소스, 초안 재조회, 저장 재시도 및 버전 충돌을 확인한다. 실제 ChatGPT 웹과 iPhone에서도 입력창 표시와 다시 열기 동작을 검증해야 한다.

### Vercel HTTPS 배포 (Neon + OAuth)

Vercel Hobby 프로젝트의 루트는 `workout-mcp/`, 프레임워크는 FastAPI로 설정한다. Neon Free PostgreSQL을 연결해서 Vercel 환경에 `DATABASE_URL`을 설정한다. 이 DB에는 실제 운동 기록이 있으므로 합성 데이터 테스트는 운영 계정이 아닌 별도 DB(`WORKOUT_TEST_POSTGRES_DSN`)에서만 한다.

OAuth 2.1 제공자에는 배포된 `https://<project>.vercel.app/mcp`를 리소스로 등록한다. ChatGPT와 호환되는 OAuth 클라이언트 등록, PKCE, 해당 URL을 `aud`에 포함하는 RS256 JWT 액세스 토큰, `profile` 스코프가 필요하다. Vercel 프로젝트에 다음 값을 설정한다.

- `WORKOUT_MCP_RESOURCE_URL`에는 동일한 공개 HTTPS MCP 주소를 넣는다.
- `WORKOUT_OAUTH_ISSUER`에는 제공자의 메타데이터가 게시하는 정확한 발급자 주소를 넣는다.
- `WORKOUT_OAUTH_JWKS_URL`은 공개 키 주소가 발급자 기준 `/.well-known/jwks.json`과 다를 때만 설정한다.

ChatGPT의 사용자 지정 MCP 서버에서 위 HTTPS 주소를 OAuth로 연결한다. 이 배포는 토큰의 발급자와 사용자 ID로 초안, 확인 토큰, 확정 기록을 분리한다. 위젯의 최근 기록은 로그인한 사용자의 Neon 확정 기록에서 읽는다. 준비 단계는 미리보기만 생성하며, 확인 단계는 PostgreSQL 트랜잭션에서 확정 기록과 재시도 응답을 함께 저장한다. Drive 기록 이관은 아래 절차를 따른다.

로컬 PostgreSQL 격리 테스트는 `WORKOUT_TEST_POSTGRES_DSN`에 전용 테스트 DB 연결을 설정한 후 `python -m unittest tests.test_hosted_demo tests.test_drive_import -v`로 실행한다.

### 루틴 변경 (ChatGPT 대화)

루틴은 계정별로 Neon에 버전으로 저장한다(`workout_private_routines`). 한 번도 바꾸지 않은 계정은 `config/routines.json`이 버전 0이다. 위젯과 웹앱은 현재 버전의 루틴을 읽는다.

ChatGPT가 직접 호출하는 도구 3개(`visibility: app`이 아님):

- `list_routines(version?)`: 현재 루틴 전체, 기록된 종목 이름(`known_exercises`), 최근 버전, 입력 제한. `version`을 주면 그 버전(되돌리기용).
- `propose_routine_change(routines, note?)`: 변경 후 루틴 **전체**를 받아 검증하고 변경 내용(`lines`)과 기록 연결 경고(`warnings`)를 돌려준다. 저장하지 않는다. 빠진 루틴은 삭제로 본다.
- `apply_routine_change(token)`: 사용자가 확인한 제안만 적용한다. 미리보기 이후 루틴이 바뀌었거나 15분이 지나면 거부하고, 같은 토큰 재호출은 같은 결과를 돌려준다.

지난 기록과 다음 목표는 종목 이름으로 이어지므로, 기록에 없는 새 이름과 비슷한 기존 이름을 경고한다. 운동 기록 자체는 바뀌지 않는다. 배포 후 ChatGPT 앱 설정에서 "도구 새로 고침"을 해야 새 도구가 보인다.

### 웹앱 (`/app`)

같은 Vercel 배포에서 `https://<project>.vercel.app/app`으로 브라우저용 화면을 제공한다. iPhone·Android에서 홈 화면에 추가하면 앱처럼 열린다(`manifest.webmanifest`, 아이콘).

- 화면은 ChatGPT 위젯(`frontend/widget.html`)을 그대로 쓰고, `frontend/web-auth.js`가 Clerk 로그인(clerk-js@6, @clerk/ui@1)을 붙인다.
- 위젯은 `/api/tool`로 ChatGPT와 같은 6개 도구를 호출한다. 요청마다 `Authorization: Bearer <Clerk 세션 토큰>`을 보내고, 서버는 RS256 서명, 발급자, 만료, `azp`(이 사이트 출처)를 검사한다. 다른 사이트에서 받은 토큰이나 ChatGPT OAuth 토큰은 받지 않는다.
- 세션 토큰과 ChatGPT OAuth 토큰은 발급자와 사용자 ID가 같으므로 `owner_for(issuer, subject)`가 같아 같은 기록을 본다.
- 공개 키는 Clerk 개발 인스턴스면 발급자 주소에서 계산한다. 운영 인스턴스로 바꾸면 `WORKOUT_CLERK_PUBLISHABLE_KEY`를 설정한다.
- 가입은 Clerk Access mode가 Invite-only이므로 다른 사용자는 Clerk 대시보드 Invitations로 초대한다. 개발 인스턴스는 사용자 100명 제한이 있다.

### Drive 기록 이관 (`scripts/import_drive.py`)

Drive 원본은 수정하지 않는다. Drive에서 내려받은 사본을 Git 체크아웃 밖에 두고 `workout-mcp/`에서 실행한다.

```sh
python -m scripts.import_drive plan ~/Downloads/workout_log.xlsm /tmp/workout-plan.json   # 읽기만, DB 접속 없음
DATABASE_URL=... python -m scripts.import_drive apply /tmp/workout-plan.json --owner-from-db
```

- `plan`은 표 범위(`WorkoutLogTable`)의 운동 칸만 읽는다. 중량 문구를 해석하지 못한 칸은 원문을 보존한 채 중량을 비우고 `note`를 남긴다. 반복수를 해석하지 못한 칸은 제외 목록으로 보고한다. 같은 날짜에 같은 종목이 두 번 있으면 중단한다.
- `apply`는 한 트랜잭션에서 실행한다. 같은 계정·날짜·종목에 같은 기록이 이미 있으면 건너뛰고, 내용이 다르면 아무것도 바꾸지 않고 중단한다. 다시 실행해도 결과가 같다.
- 계정은 `--owner-from-db`(DB에 계정이 정확히 하나일 때) 또는 `--issuer <OAuth 발급자> --subject <사용자 ID>`로 지정한다. 앱과 같은 `owner_for(issuer, subject)` 해시를 쓴다.
- 이관한 기록은 `record.source = "drive-import"`와 원본 셀 위치(`source_cell`)를 가진다. 위젯은 현재 루틴의 종목 이름과 정확히 같은 기록만 최근 기록으로 표시한다.

## 3. 설계 및 주요 상태

```
frontend/widget.html -> MCP Apps bridge -> backend/mcp_server.py
                                    -> backend/service.py
                                         |-- config/routines.json
                                         |-- SQLite drafts + confirmations
                                         |-- backend/workbook.py
                                         `-- LocalRepo / DriveRepo
```

UI는 고정 HTML/CSS/JS로 구성한다. 입력 이벤트는 해당 세트만 갱신한다. 세트 추가와 삭제 후에도 각 세트의 고유 ID와 입력값을 보존한다. 초안은 루틴과 날짜를 키로 저장하고 SQLite 트랜잭션에서 revision을 비교한다. 편집을 멈추면 450ms 후 저장하고, 화면 안에서 날짜나 루틴을 바꾸기 전에는 진행 중인 편집의 저장을 기다린다. 저장에 실패하면 현재 화면에서 재시도하거나 텍스트로 복사할 수 있다. 새 대화에서는 서버가 저장을 확인한 마지막 초안을 복원한다. 서버 확인 전에 카드나 탭을 강제로 닫으면 마지막 입력은 유실될 수 있다. 현재 앱은 한 사용자 기준이다.

루틴 순서 및 기본 세트 수는 현재 설치된 workout-manager 스킬에서 옮겼다. 현재 읽은 스킬에는 PUSH A/B에 케이블 푸시다운이 명시되어 그대로 유지했다. 기록명은 원본의 정확한 이름을 사용한다(예: 바벨 인클라인 벤치프레스, 시티드 컬 (머신)). 점진적 과부하는 동일 중량에서 반복수 증가를 우선하는 보수적 규칙이며 증량 단위/컨디션은 추측하지 않는다. 기록이 없으면 빈칸, 단위는 기존 기록 또는 사용자가 명시한 값만 사용한다.

## 4. 원본 검증 및 저장 흐름

1. 원본 ID 또는 데모 파일 확정 → 최신 다운로드 → 시트/헤더/테이블/셀 검증.
2. 완료 종목의 활성 세트만 정규화. 한 종목 내 세트별 중량/단위가 다르면 현재 원본 형식에 맞지 않아 저장 차단.
3. 저장 전 원본 재조회 → 동일 기록 중복 제거, 날짜/종목 충돌 차단, 기존 행에 추가(최대 8종목) 또는 새 날짜 행 삽입.
4. 원본 ZIP 내 시트 및 테이블 XML만 수정. 다른 ZIP 구성 요소는 그대로 유지. 병합 범위/테이블 필터 조정, 최근 요약에 새로운 항목 추가, 기존 운동 내역 및 추가 셀 검증. 수식, 차트, 정의 이름 등 미지원 구조는 쓰기 차단. 실제 관측 파일에는 VBA 프로젝트가 없었으며 임의의 매크로/복잡한 통합 문서 지원을 보장하지 않는다.
5. 15분 유효한 확인 토큰 생성. 실제 저장 전 버전 재확인. 확인 전 원본 미변경. 결과가 불명확하면 `verification_pending`, 무조건 재업로드 금지. 확인 토큰 재호출은 검증된 결과 재사용 또는 읽기만 재시도.
6. 동일 파일에 업데이트 후 바이트 해시 및 실제 셀 재검증. Drive 원본 수정은 기본 비활성화.

## 5. 실제 Google Drive 연결 (미완료, 기본 비활성화)

ChatGPT의 Google Drive 연결은 별도 MCP 서버가 자동으로 사용할 수 없다. 별도 Google Cloud 프로젝트 및 Drive API 인증을 구성해야 한다. 개인 단일 사용자 앱이라면 원본 파일에 최소 범위로 접근 가능한 서비스 계정이나 사용자 OAuth를 구성한다. ADC는 `google-auth`로 읽는다. 원본 ID는 서버 환경변수로만 관리한다. 토큰과 개인 원본은 이 프로젝트에 포함하지 않는다.

Drive adapter는 Google Drive API `files.get` + `alt=media`, `files.update`의 media upload를 구현했다. 다만 실제 인증 및 원본 쓰기 통합 테스트는 하지 않았다. `WORKOUT_MODE=drive`, `WORKOUT_SOURCE_ID`, `WORKOUT_PRIVATE_GATEWAY=yes`가 있어야 Drive 모드 기동이 가능하다. `WORKOUT_PRIVATE_GATEWAY`는 배포 전 수동 안전 게이트이지 인증 구현이 아니다. 실제 HTTP 인증/사용자 분리, 인증된 게이트웨이 검증 전에는 공개 배포 금지. 실제 쓰기 플래그 `WORKOUT_ENABLE_DRIVE_WRITE`는 비워 둔다. 원본이 아닌 별도 테스트 파일에서 성공·충돌·재검증 테스트 완료 후에만 쓰기를 활성화할 수 있다. Drive API 업데이트의 외부 동시 편집에 대한 원자적 CAS는 확인되지 않았으므로 단일 쓰기 프로세스 및 외부 편집 중지 조건이 필요하다. 실제 원본에서 직접 테스트하지 않는다.

## 6. 테스트

```sh
python -m unittest discover -s tests -p test_mcp.py -v
python -m pip install pytest playwright
python -m playwright install chromium
# 기본 Chromium 경로가 다르면 환경변수로 지정
python -m pytest -q tests/test_service.py
WORKOUT_TEST_SOURCE=/path/to/downloaded-copy.xlsm python -m pytest -q tests/test_service.py
CHROMIUM_PATH=/path/to/chromium python -m pytest -q tests/test_ui.py
```

`test_ui.py`는 브라우저 DOM에서 실제 widget.html을 실행하고 테스트 바인딩을 통해 실제 Service를 호출한다. 로컬 HTTP/MCP 호스트 통합은 별도 검증 대상이다.

## 7. 구현 범위 및 남은 단계

- 구현: 고정 6개 루틴 UI, SQLite 초안, 저장 미리보기 및 확인 토큰, 중복과 충돌 차단, 합성 통합 문서 읽기와 쓰기, MCP SDK 연결, OAuth 계정별 Neon 초안·확정 기록, Drive 기록 이관 스크립트.
- 검증할 항목: 실제 ChatGPT 웹과 iPhone에서 화면 열기 및 복원, 인증된 Drive 복사본에서 쓰기 및 재조회, 원본 쓰기 안전성.
- 기존 전체 워크플로의 미구현 항목: 자연어 운동 기록 파서 및 직접 저장 요청, 기존 기록 수정 전용 확인 흐름, 루틴 설정 변경 UI, 세트 5개 초과 입력 UI, 실제 사용자 OAuth/인증 게이트웨이, 앱 호스트 상태 확장과 종료 시점의 보존, React/Zustand 구현(필요할 경우). 현재 원본 저장 충돌 시 임의 수정하지 않는다.
- 기존 플러그인은 앱 통합이 검증되기 전까지 보존한다.

## 공식 참조
- https://developers.openai.com/plugins/build/app-quickstart
- https://developers.openai.com/plugins/build/chatgpt-ui
- https://developers.google.com/workspace/drive/api/reference/rest/v3/files/update
