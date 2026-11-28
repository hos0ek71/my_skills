# 운동 기록 앱 (workout-mcp)

ChatGPT 안에서 쓰는 운동 기록 앱(MCP Apps)과 같은 화면의 웹앱. 루틴을 고르면 입력 화면이 열리고, 지난 기록으로 오늘 목표를 제안하고, 입력값을 초안으로 자동 저장한 뒤 확인을 거쳐 확정 기록으로 저장한다. ChatGPT에 말로 요청해 루틴을 바꿀 수 있다.

**현재 상태** · Vercel Hobby 프로젝트 `workout-app-example`에 배포 · Neon Free PostgreSQL · Clerk 개발 인스턴스(Invite-only) · 2026-11-28 Drive 기록 175개 이관 · PR #7(Draft)

## 핵심 기능

- **ChatGPT 위젯**: `@운동 기록 앱`으로 열고 루틴을 고른다. 루틴은 계정별로 바꿀 수 있다.
- **최근 기록과 다음 목표**: 종목별 마지막 확정 기록을 보여 주고, 같은 중량에서 반복수 1~2회 증가를 목표로 제안한다. 세트마다 다른 중량(예: 35/30/30)도 저장하고 목표에 반영한다.
- **초안 자동 저장**: 입력을 멈추면 0.45초 뒤 저장하고, 다시 열면 복원한다. 다른 화면에서 고친 초안은 덮어쓰지 않는다.
- **확정 저장**: 완료 체크한 종목만 검증·미리보기 → 확인(15분 안) 두 단계로 저장한다. 다시 시도해도 두 번 저장되지 않는다. 저장 완료, 이미 저장됨, 실패(원인 종목 표시, 다시 시도) 결과 카드를 보여 준다.
- **웹앱 `/app`**: 같은 화면을 브라우저에서 Clerk 로그인으로 쓴다. 홈 화면에 추가할 수 있고 ChatGPT와 같은 기록을 본다.
- **말로 루틴 변경**: 조회 → 미리보기 → 적용. 작은 수정부터 전체 교체까지 같은 방식이고, 이전 버전으로 되돌릴 수 있다. 지난 기록과 연결이 끊기는 종목 이름을 경고한다.
- **Drive 기록 이관**: 예전 엑셀 기록을 계정별 확정 기록으로 옮기는 스크립트.

## 아키텍처

```mermaid
flowchart LR
    subgraph User["사용자"]
        GPT["ChatGPT<br/>운동 기록 앱"]
        WEB["브라우저 /app<br/>홈 화면 추가"]
    end
    CLERK["Clerk<br/>OAuth 토큰 · 세션 토큰 발급"]
    subgraph Vercel["Vercel · FastAPI app.py"]
        MCP["/mcp<br/>MCP 도구 9개 · 위젯 리소스"]
        API["/app · /api/tool<br/>같은 위젯 · 도구 6개"]
        SVC["NeonWorkoutService<br/>검증 · 목표 계산 · 루틴 버전"]
    end
    DB[("Neon PostgreSQL<br/>초안 · 확정 기록 · 저장 확인<br/>루틴 버전 · 루틴 제안")]
    GPT -. "로그인 1회" .-> CLERK
    WEB -. "로그인" .-> CLERK
    GPT -- "OAuth 액세스 토큰" --> MCP
    WEB -- "Clerk 세션 토큰" --> API
    MCP --> SVC
    API --> SVC
    SVC -- "owner = hash(발급자, 사용자 ID)" --> DB
```

ChatGPT는 앱을 연결할 때 한 번 로그인한 뒤 토큰을 보관하고 요청마다 보낸다. 웹앱은 Clerk 세션 토큰을 보낸다. 두 토큰은 발급자와 사용자 ID가 같으므로 같은 계정(owner)으로 저장된다.

| 파일 | 역할 |
| --- | --- |
| `app.py` | FastAPI 진입점. `/mcp`(Streamable HTTP, stateless, JSON 응답), OAuth 보호 자원 메타데이터, 웹 라우트 |
| `backend/mcp_server.py` | MCP 도구 9개, 위젯 리소스 `ui://workout/v1.html`(`text/html;profile=mcp-app`), 서버 지침 |
| `backend/web.py` | `/app` 페이지, manifest·아이콘, `/api/tool`, Clerk 세션 토큰 검증 |
| `backend/oauth.py` | ChatGPT OAuth 액세스 토큰 검증 |
| `backend/neon_service.py` | 계정별 서비스: 루틴 버전, 최근 기록, 목표, 저장 |
| `backend/service.py` | 입력 정규화·검증, 목표 계산, 초안 revision (레거시 엑셀 모드와 공용) |
| `backend/postgres_store.py` | 계정별 SQL, `owner_for(issuer, subject)` |
| `backend/routines.py` | 루틴 형식 변환, 검증, 변경 요약과 기록 연결 경고 |
| `frontend/widget.html` | 위젯 화면(HTML/CSS/JS). ChatGPT와 웹앱 공용 |
| `frontend/web-auth.js` | 웹앱 로그인 셸(clerk-js@6, @clerk/ui@1) |
| `config/routines.json` | 기본 루틴(버전 0) |
| `scripts/import_drive.py` | Drive 엑셀 기록 이관 |

## 동작 흐름

### 기록 저장

1. `open_workout` → 루틴 선택 화면. 루틴을 고르면 `get_routine`(최근 기록·목표)과 `get_draft`(초안 복원)를 호출한다.
2. 입력할 때마다 `save_draft`가 revision을 비교해 초안을 저장한다. 키는 `v1:<루틴>:<날짜>`다.
3. **저장 검증 및 미리보기** → `prepare_save`: 완료한 종목만 정규화·검증하고, 같은 날짜·종목에 다른 값이 이미 있으면 거부한다. 통과하면 15분짜리 확인 토큰을 만든다.
4. **확인 · 운동 기록 저장** → `commit_save`: 한 트랜잭션에서 확정 기록과 결과를 저장한다. 같은 토큰을 다시 보내면 같은 결과를 돌려준다.

규칙: 같은 날짜·종목은 한 번만 저장되고 저장된 기록은 아직 수정할 수 없다. 풀업·딥스는 중량 0이나 빈칸이면 맨몸으로 저장한다. 화면은 종목당 세트 5개까지 입력할 수 있다. 오류 메시지는 종목과 세트를 함께 알려 준다.

### 루틴 변경 (ChatGPT 대화)

1. `list_routines`: 현재 루틴 전체, 기록된 종목 이름(`known_exercises`), 최근 버전(0은 기본 루틴), 입력 제한.
2. `propose_routine_change(routines, note?)`: 변경 후 루틴 **전체**를 받아 검증하고 변경 내용(`lines`)과 경고(`warnings`)를 돌려준다. 저장하지 않는다. 빠진 루틴은 삭제로 본다.
3. 사용자가 확인하면 `apply_routine_change(token)`: 새 버전으로 저장한다. 미리보기 이후 루틴이 바뀌었거나 15분이 지나면 거부하고, 같은 토큰 재호출은 같은 결과를 돌려준다.
4. 되돌리기: `list_routines(version=N)`의 루틴을 다시 제안하고 적용한다.

최근 기록과 목표는 종목 이름으로 이어진다. 기록에 없는 새 이름은 경고하고, 비슷한 기존 이름(예: `벤치 프레스` ↔ `벤치프레스`)을 알려 준다. 루틴을 바꿔도 운동 기록은 바뀌지 않는다.

## 빠른 시작

### 사용

- ChatGPT: `@운동 기록 앱 PULL A 열어줘`, `@운동 기록 앱 PUSH A에서 체스트프레스 빼고 딥스 3세트 넣어줘`
- 웹: `https://workout.example.com/app` → 로그인. iPhone은 Safari 공유 → 홈 화면에 추가.
- 다른 사용자: Clerk 대시보드 → Users → Invitations에서 초대한다(Invite-only).

### 개발과 테스트

```sh
cd workout-mcp
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -m unittest tests.test_web tests.test_routines tests.test_mcp tests.test_oauth \
  tests.test_drive_import tests.test_hosted_demo tests.test_neon_rules
python -m pytest -q tests/test_service.py
```

Postgres가 필요한 테스트는 `WORKOUT_TEST_POSTGRES_DSN`이 있을 때만 실행된다. **운영 DB를 쓰지 않는다.** Homebrew PostgreSQL로 임시 DB를 띄우는 예:

```sh
initdb -D /tmp/workout-pg -U tester --auth=trust -E UTF8
pg_ctl -D /tmp/workout-pg -o "-p 55432 -c listen_addresses=127.0.0.1" -l /tmp/workout-pg.log -w start
createdb -h 127.0.0.1 -p 55432 -U tester workout_test
export WORKOUT_TEST_POSTGRES_DSN=postgresql://tester@127.0.0.1:55432/workout_test
# 끝나면: pg_ctl -D /tmp/workout-pg -m fast stop && rm -rf /tmp/workout-pg
```

위젯 화면만 빠르게 볼 때는 로그인 없는 엑셀 데모 모드(`python -m backend.preview`)를 쓸 수 있다. [레거시 문서](docs/legacy-drive.md) 참고.

### 배포

Git 연동 없이 `workout-mcp/` 폴더에서 CLI로 배포한다(Vercel 프로젝트의 Root Directory는 `.`, 프레임워크는 `vercel.json`의 FastAPI).

```sh
cd workout-mcp
npx vercel login
npx vercel link --yes --project workout-app-example
npx vercel deploy --prod --yes
npx vercel logout
```

`vercel link`가 만드는 `.vercel/`, `.env.local`(OIDC 토큰)과 `.gitignore` 변경은 커밋하지 않는다. `tests/`, `scripts/`, 데이터 파일은 `.vercelignore`로 배포에서 빠진다. 배포 후 확인:

```sh
B=https://workout.example.com
curl -s -o /dev/null -w '%{http_code}\n' -X POST $B/mcp -d '{}'        # 401
curl -s -o /dev/null -w '%{http_code}\n' -X POST $B/api/tool -d '{}'   # 401
curl -s $B/.well-known/oauth-protected-resource/mcp                      # 발급자 확인
```

MCP 도구를 추가·변경했으면 ChatGPT 설정 → 플러그인 → 운동 기록 앱 → **도구 새로 고침**을 누른다.

## 설정 (Vercel 환경변수)

| 변수 | 필수 | 설명 |
| --- | --- | --- |
| `DATABASE_URL` | 예 | Neon 연결 문자열. Vercel의 Neon 연동이 설정한다 |
| `WORKOUT_OAUTH_ISSUER` | 예 | Clerk Frontend API 주소. 토큰 `iss`와 정확히 같아야 한다 |
| `WORKOUT_MCP_RESOURCE_URL` | 예 | 공개 `https://<project>.vercel.app/mcp`. OAuth 토큰 `aud`, 웹앱 출처 계산에 쓴다 |
| `WORKOUT_OAUTH_JWKS_URL` | 아니요 | 공개 키 주소가 `<issuer>/.well-known/jwks.json`이 아닐 때만 |
| `WORKOUT_CLERK_PUBLISHABLE_KEY` | 아니요 | 개발 인스턴스는 발급자 주소에서 계산한다. 운영 인스턴스로 바꾸면 필수 |
| `WORKOUT_TEST_POSTGRES_DSN` | 테스트 | 테스트 전용 DB |

발급자나 리소스 주소가 없으면 `/mcp`는 503을 돌려준다.

## 도구와 API

| MCP 도구 | 호출 주체 | 역할 |
| --- | --- | --- |
| `open_workout` | 모델 | 위젯을 연다(선택: 루틴) |
| `get_routine` | 위젯 | 루틴 구성, 종목별 최근 기록과 목표 |
| `get_draft` / `save_draft` | 위젯 | 초안 조회 / revision 비교 저장 |
| `prepare_save` / `commit_save` | 위젯 | 저장 검증·미리보기 / 확정 저장 |
| `list_routines` | 모델 | 루틴 전체, 기록된 종목 이름, 버전 목록 |
| `propose_routine_change` | 모델 | 루틴 변경 미리보기(저장 안 함) |
| `apply_routine_change` | 모델 | 확인된 변경 적용 |

위젯 전용 도구는 `visibility: app`으로 모델에게 보이지 않는다.

| 웹 경로 | 설명 |
| --- | --- |
| `GET /` | `/app`으로 이동 |
| `GET /app` | 웹앱 페이지(위젯 + 로그인 셸) |
| `GET /manifest.webmanifest`, `/icon-512.png`, `/apple-touch-icon.png` | 홈 화면 추가용 |
| `POST /api/tool` | 위젯 도구 6개 실행. `{"name", "arguments"}` → `{"structuredContent"}` |
| `GET /.well-known/oauth-protected-resource/mcp` | OAuth 보호 자원 메타데이터 |

## 데이터 모델 (Neon)

| 테이블 | 키 | 내용 |
| --- | --- | --- |
| `workout_private_drafts` | owner, id | 초안 JSON, revision |
| `workout_private_records` | owner, workout_date, exercise | 확정 기록(routine, memo, record JSONB) |
| `workout_private_confirmations` | owner, token | 저장 확인 토큰, 미리보기, 결과 |
| `workout_private_routines` | owner, version | 적용된 루틴 전체(JSONB), 메모. 행이 없으면 기본 루틴(버전 0) |
| `workout_private_routine_proposals` | owner, token | 루틴 변경 제안, 기준 버전, 변경 요약, 적용 버전 |

`record`는 `name`, `text`, `weight`(세트별로 다르면 `null`), `weights`(세트별 중량), `reps`, `unit`, `bodyweight`를 가진다. 이관한 기록은 `source: "drive-import"`, `source_cell`도 가진다. `owner`는 `sha256(JSON[발급자, 사용자 ID])`다.

## 보안

- **ChatGPT 요청**: RS256 JWT 서명, `iss`, `aud`(리소스 주소), `exp`, `sub`, `profile` 범위를 검사한다. 없거나 틀리면 401과 보호 자원 메타데이터 주소를 돌려준다. 허용 Host는 배포 주소, 허용 Origin은 `https://chatgpt.com`이다. `/mcp` 응답은 캐시하지 않는다.
- **웹앱 요청**: Clerk 세션 토큰의 RS256 서명, `iss`, `exp`·`nbf`, `azp`(이 사이트 출처)를 검사하고 `sts: pending` 세션을 거부한다. 요청 Origin도 확인한다. ChatGPT용 토큰이나 다른 사이트 토큰은 받지 않는다. `/app`은 다른 사이트의 iframe에 넣을 수 없다.
- **계정 분리**: 모든 조회·저장에 owner 조건이 붙는다.
- **가입**: Clerk Access mode는 Invite-only다.
- 운영 DB에는 실제 기록이 있다. 테스트는 `WORKOUT_TEST_POSTGRES_DSN`의 별도 DB에서만 한다.

## 운영과 비용 (2026-11 기준)

- **Vercel Hobby**: 개인·비상업 용도. 한도를 넘으면 결제되지 않고 팀 전체가 일시 정지된다. 주요 한도는 월 Active CPU 4시간, 요청 100만 회. 운동 1회(5종목)는 요청 약 100회, CPU 수 초 수준이다.
- **Neon Free**: 프로젝트당 월 100 CU-시간, 저장 1 GB, 전송 5 GB. 5분 동안 요청이 없으면 자동으로 멈춘다.
- **Clerk 개발 인스턴스**: 사용자 100명, 인증 메일 월 100통 제한. 로그인 화면에 Development mode가 표시된다. 상품화하려면 운영 인스턴스와 도메인이 필요하다.

## Drive 기록 이관 (`scripts/import_drive.py`)

Drive 원본은 수정하지 않는다. 내려받은 사본을 Git 체크아웃 밖에 두고 `workout-mcp/`에서 실행한다.

```sh
python -m scripts.import_drive plan ~/Downloads/workout_log.xlsm /tmp/workout-plan.json   # 읽기만, DB 접속 없음
DATABASE_URL=... python -m scripts.import_drive apply /tmp/workout-plan.json --owner-from-db
```

- `plan`은 표 범위(`WorkoutLogTable`)의 운동 칸만 읽는다. 중량 문구를 해석하지 못한 칸은 원문을 보존한 채 중량을 비우고 `note`를 남긴다. 반복수를 해석하지 못한 칸은 제외 목록으로 보고한다. 같은 날짜에 같은 종목이 두 번 있으면 중단한다.
- `apply`는 한 트랜잭션에서 실행한다. 같은 계정·날짜·종목에 같은 기록이 이미 있으면 건너뛰고, 내용이 다르면 아무것도 바꾸지 않고 중단한다. 다시 실행해도 결과가 같다.
- 계정은 `--owner-from-db`(DB에 계정이 정확히 하나일 때) 또는 `--issuer <발급자> --subject <사용자 ID>`로 지정한다.

## 화면 구현 메모

- 위젯은 프레임워크 없는 고정 HTML/CSS/JS다. 입력 이벤트는 해당 세트만 갱신하고, 세트를 추가·삭제해도 각 세트의 ID와 입력값을 보존한다.
- 날짜나 루틴을 바꾸기 전에는 진행 중인 초안 저장을 기다린다. 초안 저장에 실패하면 다시 시도하거나 텍스트로 복사할 수 있다. 서버가 저장을 확인하기 전에 탭을 강제로 닫으면 마지막 입력은 사라질 수 있다.
- 목표는 같은 중량에서 반복수를 늘리는 보수적 규칙이며, 증량 단위와 컨디션은 추측하지 않는다. 기록이 없으면 빈칸, 단위는 기록이나 사용자가 정한 값만 쓴다.
- 기본 루틴과 종목 이름은 예전 workout-manager 스킬과 Drive 엑셀의 정확한 이름을 따랐다.

## 레거시: Drive 엑셀 모드

처음에는 Mac 로컬 서버가 Drive의 `workout_log.xlsm`에 직접 기록했다. 지금은 운영에서 쓰지 않으며, 엑셀 읽기는 이관 스크립트가, 로컬 모드는 일부 테스트와 위젯 미리보기가 쓴다. 자세한 내용은 [docs/legacy-drive.md](docs/legacy-drive.md).

## 남은 일

- 웹앱의 루틴 편집 화면(지금은 ChatGPT 대화로만 변경).
- 저장된 기록 수정, 말로 기록하기.
- 로그인 화면 한국어화와 Clerk 애플리케이션 이름 정리.
- 상품화: Clerk 운영 인스턴스와 도메인, Vercel 유료 플랜(비상업 조건), 앱 안 계정 삭제.
- Git 연동 자동 배포, 운영 프로젝트 이름 정리(`synthetic-pr7`).
- `tests/test_ui.py`(Playwright) 정기 실행.

## 참고

- https://developers.openai.com/plugins/build/app-quickstart
- https://developers.openai.com/plugins/build/chatgpt-ui
- https://clerk.com/docs/quickstarts/javascript
- https://clerk.com/docs/guides/sessions/manual-jwt-verification
