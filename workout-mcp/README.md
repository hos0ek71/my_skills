# 운동 기록 앱 (workout-mcp)

## 프로젝트 소개

ChatGPT와 웹에서 루틴별 운동 기록을 입력하고 이전 기록을 바탕으로 오늘 목표를 확인하는 앱이다. ChatGPT 위젯과 브라우저가 같은 계정의 초안, 확정 기록과 루틴을 사용하므로 화면을 바꿔도 이어서 기록할 수 있다.

## 핵심 기능

| 기능 | 구현 |
| --- | --- |
| ChatGPT 위젯 | `@운동 기록 앱`으로 열고 계정별 루틴을 고른다. |
| 최근 기록과 다음 목표 | 종목별 마지막 기록을 보여 주고 같은 중량에서 반복수 1~2회 증가를 제안한다. 세트마다 다른 중량(예: 35/30/30)도 저장하고 목표에 반영한다. |
| 점진적 과부하 분석 | 확정 기록을 바탕으로 종목 카드에 상태와 추이를 보여 준다. 진행 상황 화면에서는 전체 종목을 보고 날짜별 상세 그래프를 열 수 있다. |
| 초안 자동 저장 | 입력을 멈추면 0.45초 뒤 저장하고 다시 열면 복원한다. 초안 revision을 비교해 다른 화면에서 먼저 고친 초안을 보호한다. |
| 확정 저장 | 완료 체크한 종목만 검증·미리보기 → 확인(15분 안)으로 저장한다. 동일 요청의 재시도는 저장 결과를 재사용한다. 저장 완료, 이미 저장됨, 실패(원인 종목과 재시도) 결과 카드를 보여 준다. |
| 웹앱 `/app` | 브라우저에서 Clerk로 로그인해 ChatGPT와 같은 화면과 기록을 사용한다. 홈 화면에 추가할 수 있다. |
| 말로 루틴 변경 | 작은 수정부터 전체 교체까지 조회 → 미리보기 → 적용을 거친다. 이전 버전으로 되돌릴 수 있고 기록 연결이 끊기는 종목명을 경고한다. |
| Drive 기록 이관 | 예전 엑셀 기록을 계정별 확정 기록으로 옮긴다. |

기술 스택은 Python 3.10+, FastAPI, MCP Python SDK, Clerk, Vercel, Neon PostgreSQL이다. ChatGPT 위젯과 웹앱은 HTML·CSS·JavaScript 화면을 공유한다. [해시 고정 의존성](requirements.txt)

<a name="아키텍처"></a>

## 시스템 아키텍처

```mermaid
flowchart LR
    subgraph User["사용자"]
        GPT["ChatGPT<br/>운동 기록 앱"]
        WEB["브라우저 /app<br/>홈 화면 추가"]
    end
    CLERK["Clerk<br/>OAuth 토큰 · 세션 토큰 발급"]
    subgraph Vercel["Vercel · FastAPI app.py"]
        MCP["/mcp<br/>MCP 도구 10개 · 위젯 리소스"]
        API["/app · /api/tool<br/>같은 위젯 · 도구 7개"]
        SVC["NeonWorkoutService<br/>검증 · 목표 계산 · 진행 분석 · 루틴 버전"]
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

ChatGPT는 앱을 연결할 때 로그인한 뒤 요청마다 OAuth 토큰을 보내고 웹앱은 Clerk 세션 토큰을 보낸다. 두 토큰의 발급자와 사용자 ID가 같으면 서비스는 같은 `owner`로 초안·기록·루틴을 조회하고 저장한다.

### 도구와 API

| MCP 도구 | 호출 주체 | 역할 |
| --- | --- | --- |
| `open_workout` | 모델 | 위젯을 연다(선택: 루틴) |
| `get_routine` | 위젯 | 루틴 구성, 종목별 최근 기록과 목표 |
| `get_draft` / `save_draft` | 위젯 | 초안 조회 / revision 비교 저장 |
| `prepare_save` / `commit_save` | 위젯 | 저장 검증·미리보기 / 확정 저장 |
| `get_progress` | 모델·위젯 | 읽기 전용 진행 조회. 전체 종목 또는 `exercise`로 지정한 한 종목의 날짜별 기록 |
| `list_routines` | 모델 | 루틴 전체, 기록된 종목 이름, 버전 목록 |
| `propose_routine_change` | 모델 | 루틴 변경 미리보기(저장 안 함) |
| `apply_routine_change` | 모델 | 확인된 변경 적용 |

위젯 전용 도구는 `visibility: app`으로 모델에게 보이지 않는다.

| 웹 경로 | 설명 |
| --- | --- |
| `GET /` | `/app`으로 이동 |
| `GET /app` | 웹앱 페이지(위젯 + 로그인 셸) |
| `GET /manifest.webmanifest`, `/icon-512.png`, `/apple-touch-icon.png` | 홈 화면 추가용 |
| `POST /api/tool` | 위젯 도구 7개 실행. `{"name", "arguments"}` → `{"structuredContent"}` |
| `GET /.well-known/oauth-protected-resource/mcp` | OAuth 보호 자원 메타데이터 |

## 저장소 구성

```text
workout-mcp/
├── app.py
├── backend/
│   ├── mcp_server.py
│   ├── oauth.py
│   ├── web.py
│   ├── neon_service.py
│   ├── postgres_store.py
│   ├── progress.py
│   ├── service.py
│   └── routines.py
├── frontend/
│   ├── widget.html
│   └── web-auth.js
├── config/routines.json
├── scripts/import_drive.py
├── docs/legacy-drive.md
├── requirements.txt
├── requirements-test.txt
├── tests/
└── vercel.json
```

| 경로 | 역할 |
| --- | --- |
| `app.py` | FastAPI 진입점. `/mcp`(Streamable HTTP, stateless, JSON 응답), OAuth 보호 자원 메타데이터, 웹 라우트 |
| `backend/mcp_server.py` | MCP 도구 10개, 위젯 리소스 `ui://workout/v1.html`(`text/html;profile=mcp-app`), 서버 지침 |
| `backend/web.py` | `/app` 페이지, manifest·아이콘, `/api/tool`, Clerk 세션 토큰 검증 |
| `backend/oauth.py` | ChatGPT OAuth 액세스 토큰 검증 |
| `backend/neon_service.py` | 계정별 서비스: 루틴 버전, 최근 기록, 목표, 저장 |
| `backend/service.py` | 입력 정규화·검증, 목표 계산, 초안 revision (레거시 엑셀 모드와 공용) |
| `backend/postgres_store.py` | 계정별 SQL, `owner_for(issuer, subject)` |
| `backend/routines.py` | 루틴 형식 변환, 검증, 변경 요약과 기록 연결 경고 |
| `backend/progress.py` | 확정 기록의 점진적 과부하 상태, 추이, 상세 기록을 계산 |
| `frontend/widget.html` | 위젯 화면(HTML/CSS/JS). ChatGPT와 웹앱 공용 |
| `frontend/web-auth.js` | 웹앱 로그인 셸(clerk-js@6.48.1, @clerk/ui@1.46.0) |
| `config/routines.json` | 기본 루틴(버전 0) |
| `scripts/import_drive.py` | Drive 엑셀 기록 이관 |

## 최초 설치

로컬 개발에는 Python 3.10+가 필요하다. 인증을 포함한 서비스 실행에는 Vercel의 FastAPI 설정, Neon PostgreSQL, Clerk 발급자와 등록된 HTTPS 리소스 주소를 준비한다. 화면을 개발할 때는 아래 합성 미리보기를 사용할 수 있다.

### 개발과 테스트

```sh
cd workout-mcp
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-test.txt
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

<a name="설정-vercel-환경변수"></a>

### Vercel 환경변수

| 변수 | 필수 | 설명 |
| --- | --- | --- |
| `DATABASE_URL` | 예 | Neon 연결 문자열. Vercel의 Neon 연동이 설정한다 |
| `WORKOUT_OAUTH_ISSUER` | 예 | Clerk Frontend API 주소. 토큰 `iss`와 정확히 같아야 한다 |
| `WORKOUT_MCP_RESOURCE_URL` | 예 | 공개 `https://<project>.vercel.app/mcp`. OAuth 토큰 `aud`, 웹앱 출처 계산에 쓴다 |
| `WORKOUT_OAUTH_JWKS_URL` | 아니요 | 공개 키 주소가 `<issuer>/.well-known/jwks.json`이 아닐 때만 |
| `WORKOUT_CLERK_PUBLISHABLE_KEY` | 아니요 | 개발 인스턴스는 발급자 주소에서 계산한다. 운영 인스턴스로 바꾸면 필수 |
| `WORKOUT_CLERK_SESSION_AUDIENCE` | 아니요 | 웹 세션에서 요구할 별도 audience. MCP 리소스 주소와 달라야 한다 |
| `WORKOUT_TEST_POSTGRES_DSN` | 테스트 | 테스트 전용 DB |

발급자나 리소스 주소가 없으면 `/mcp`는 503을 돌려준다.

## 터널 시작

**운영 Mac 터널 해당 없음.** Vercel HTTPS에 직접 연결한다. ChatGPT에 배포 주소의 `/mcp`를 등록하고 Clerk에서 로그인한다. 브라우저는 같은 서비스의 `/app`을 연다.

레거시 로컬 MCP를 별도로 점검할 때는 `python -m backend.mcp_server`로 실행한다. 로컬 주소는 `http://127.0.0.1:8788/mcp`다. 이 모드를 ChatGPT에 붙이는 경우 전용 Secure MCP Tunnel과 Mac 실행 세션을 사용한다. 로컬 코드나 의존성을 갱신한 경우 서버를 다시 시작하고, 종료할 때는 포그라운드의 로컬 서버와 터널을 각각 종료한다. 로그인·계정 분리가 없는 레거시 모드는 합성 자료 점검에만 사용한다. [레거시 실행 절차](docs/legacy-drive.md#로컬-mcp-서버)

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

<a name="빠른-시작"></a>
<a name="동작-흐름"></a>

## 매번 실행

### 사용

1. ChatGPT에서 `@운동 기록 앱 PULL A 열어줘`라고 요청하거나 웹의 `https://workout.example.com/app` 예시처럼 배포 주소의 `/app`에 로그인한다. iPhone에서는 Safari에서 공유 메뉴의 **홈 화면에 추가**를 사용할 수 있다.
2. 루틴에서 세트값을 입력하고 완료한 종목을 확인한 뒤 **저장 검증 및 미리보기**를 누른다. 최종 저장 결과를 카드에서 확인한다.
3. 루틴을 바꿀 때는 ChatGPT에서 `@운동 기록 앱 PUSH A에서 체스트프레스 빼고 딥스 3세트 넣어줘`처럼 요청하고 변경 미리보기를 확인한다.

Clerk의 Invite-only 설정에서 다른 사용자를 추가할 때는 대시보드의 **Users → Invitations**를 사용한다.

### 루틴 점검 · 격리 Preview

브라우저에서 루틴을 열고 **이 루틴 점검하기**를 누른다. 운동 목표, 우선 부위와 선택한 주간 배치에 따라 프로그램 전체의 종목 구성·볼륨·빈도·점진적 과부하·운동 목표·균형을 살펴본다. 최근 완료한 4주와 그 직전 4주를 비교하며 이번 주는 별도 집계한다. 분류할 수 없는 종목, 실제 순서·휴식 등 관측하지 못한 정보는 결과에 표시한다.

변경할 항목을 선택하면 현재 루틴의 세트 수, 반복 범위, 계획 휴식 또는 종목 순서에 대한 최종 미리보기를 제공한다. 별도 적용 버튼은 초안을 동기화한 뒤 기존 승인 서비스를 사용한다. 점검 ID와 승인 전 미리보기는 15분간 유효하다. 기록·루틴이 바뀌면 다시 분석한다.

이 기능은 기본 비활성이다. 보호된 격리 Preview 구성이 검증된 환경에서 `WORKOUT_ROUTINE_REVIEW_ENABLED=yes`가 설정돼야 노출된다. 로컬 통합 테스트는 `create_app(review_enabled=True)`와 일회용 PostgreSQL을 사용한다. 개인 목표·기록은 앱 서버에서 LangGraph로 분석하고, 웹 요청은 외부 모델을 호출하지 않는다. LangChain·Gemma 합성 연동 테스트는 이름이 정해진 가상 사례만 사용한다. [명세와 검증 기준](../docs/tasks/workout-routine-review.md)

### 진행 상황 (점진적 과부하)

루틴 선택 화면에서 **진행 상황 보기**를 누른 뒤 종목을 선택하면 날짜별 그래프를 볼 수 있다. ChatGPT에서 `@운동 기록 앱 티바로우 진행 상황 알려줘`라고 요청할 수도 있다.

같은 중량 구성에서 목표 세트의 총 반복수를 비교한다. 직전 중량에서 모든 목표 세트가 반복 범위 상단에 도달하고 새 중량에서 모두 하단 이상을 수행하면 **증량 달성**으로 표시한다. 세트별 중량이 다르면 순서가 같은 구성끼리 비교하고, lb는 kg으로 환산한다. 마지막 기록이 28일보다 오래됐거나 목표 세트 수가 부족하면 해당 상태를 표시한다.

상태와 추세는 앱의 기본 기준으로 확정 기록을 해석한 결과다. 상세 화면의 볼륨, 같은 중량에서의 최고 반복 기록, 추정 1RM(10회 이하 세트)은 보조 지표다.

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

- 기존 날짜의 임시 기록을 다시 열면 최신 루틴 순서로 표시한다. 유지한 종목의 세트와 입력값 위에 최신 목표를 보여 주며, 새 종목은 목표값을 넣고 미완료로 표시한다.
- 빠진 종목은 **보존 종목**으로 안내한다. **임시 기록 복사**에서 값을 확인할 수 있다. 같은 날짜·루틴에 같은 이름을 다시 넣으면 세트·입력값·완료 상태가 돌아온다. 보존 종목은 진행률과 확정 저장 대상에서 제외된다.
- 종목 구성이나 순서가 바뀌면 변경 전에 발급된 미확정 저장 요청을 다시 준비해야 한다. 화면에서 최신 목록을 확인하고 **저장 검증 및 미리보기**를 다시 누른다.

### 화면 구현 메모

- 위젯은 프레임워크 없는 고정 HTML/CSS/JS다. 입력 이벤트는 해당 세트만 갱신하고, 세트를 추가·삭제해도 각 세트의 ID와 입력값을 보존한다.
- 날짜나 루틴을 바꾸기 전에는 진행 중인 초안 저장을 기다린다. 초안 저장에 실패하면 다시 시도하거나 텍스트로 복사할 수 있다. 서버가 저장을 확인하기 전에 탭을 강제로 닫으면 마지막 입력은 사라질 수 있다.
- 다른 화면에서 초안을 먼저 저장해 충돌이 나면 현재 화면의 입력을 복사한 뒤 새로고침해서 최신 초안을 연다.
- 목표는 같은 중량에서 반복수를 늘리는 보수적 규칙이며, 증량 단위와 컨디션은 추측하지 않는다. 기록이 없으면 빈칸, 단위는 기록이나 사용자가 정한 값만 쓴다.
- 기본 루틴과 종목 이름은 예전 workout-manager 스킬과 Drive 엑셀의 정확한 이름을 따랐다.

## Work 실행

**전용 Work 경로 미지원.** 구현의 사용자 실행 경로는 ChatGPT의 MCP Apps 위젯과 브라우저 `/app`이다. 두 경로는 연결된 Clerk 계정의 기록에 접근한다. 이 앱에서 승인된 Work 이벤트 구독이나 후속 자동 실행을 설정하는 절차는 제공하지 않으며, Work 호스트에서의 별도 동작은 검증하지 않았다.

<a name="데이터-모델-neon"></a>

## 데이터 저장 구조

| 단계 | 데이터와 저장 위치 |
| --- | --- |
| 입력 | `config/routines.json`의 기본 루틴, 해당 계정의 지난 기록, 위젯·웹앱에서 입력한 운동 날짜와 세트값. |
| 중간 | 계정별 초안과 revision, 저장 미리보기·확인 토큰, 루틴 변경 제안과 기준 버전. |
| 결과 | Neon PostgreSQL에 확정 기록과 적용된 루틴 버전, 재요청에 사용하는 저장 확인 결과를 보관한다. |

### Neon 데이터 모델

| 테이블 | 키 | 내용 |
| --- | --- | --- |
| `workout_private_drafts` | owner, id | 초안 JSON, revision |
| `workout_private_records` | owner, workout_date, exercise | 확정 기록(routine, memo, record JSONB) |
| `workout_private_equipment_records` | owner, workout_date, slot_id, equipment_id | 기구가 지정된 확정 기록과 확정 시각. 기존 행은 기존 테이블에 보존한다. |
| `workout_private_confirmations` | owner, token | 저장 확인 토큰, 미리보기, 결과 |
| `workout_private_routines` | owner, version | 적용된 루틴 전체(JSONB), 메모. 행이 없으면 기본 루틴(버전 0) |
| `workout_private_routine_proposals` | owner, token | 루틴 변경 제안, 기준 버전, 변경 요약, 적용 버전 |

`record`는 `name`, `text`, `weight`(세트별로 다르면 `null`), `weights`(세트별 중량), `reps`, `unit`, `bodyweight`를 가진다. 이관한 기록은 `source: "drive-import"`, `source_cell`도 가진다. `owner`는 `sha256(JSON[발급자, 사용자 ID])`다.

### 기구별 운동

기존 루틴을 조회한 뒤 `너틸러스 하이로우` 같은 이름과 기존 슬롯과 같은 목표를 가진 일반 종목 행을 전체 루틴 제안에 추가한다. 서버가 유일하게 일치하는 현재 슬롯에 옵션을 붙여 미리보기를 만든다. 지원하는 운동은 하이로우(High Row)와 랫풀다운(Lat Pulldown)이며, 기구는 라이프 피트니스(Life Fitness)와 너틸러스(Nautilus)다. 브랜드를 앞이나 뒤에 붙이거나 `High Row (Nautilus)`처럼 쓸 수 있다. 기구나 슬롯이 모호하거나 목표가 다르면 제안의 확인 안내를 본 뒤 다시 요청한다.

기존 세트·반복·휴식과 버전을 보존하고, 사용자가 미리보기를 확인한 뒤 적용한다. 직접 옵션을 편집할 때 `list_routines`의 `equipment_presets` 예시를 사용할 수 있다. 이전 버전 구성으로 돌아가려면 해당 버전을 조회한 뒤 `restore_routines` 전체를 변경 없이 제안한다. 과거와 같은 구성을 일반 종목 추가로 제안하면 자동 그룹화 규칙을 적용한다. 이름에 브랜드가 있던 확정 기록과 초안도 원래 이름의 기구 미지정 데이터로 남는다.

카드에서 기구를 바꾸면 해당 기구의 초안, 최근값과 목표를 표시한다. 동일 날짜의 두 기구는 슬롯별로 별도의 미리보기를 통해 저장한다. `get_progress(slot_id="pull-b-high-row", equipment_id="life-fitness")`는 기구 이력 상세를, `equipment_id="unspecified"`는 같은 슬롯의 기구 미지정 과거 이력을 읽는다.

되돌리기 호환 빌드는 `WORKOUT_EQUIPMENT_READ_ONLY=yes`로 기구 슬롯의 초안·확정 및 옵션 변경 쓰기를 차단한다. 일반 운동, 이미 완료된 토큰의 재조회와 보관된 기구 이력은 계속 사용할 수 있다. 운영에서 새 테이블 적용과 계정별 옵션 활성화는 별도 승인을 받는다. [승인 명세와 구 런타임 제한](../docs/tasks/workout-equipment-variants.md#배포롤백과-확정-결정)

### Drive 기록 이관 (`scripts/import_drive.py`)

Drive 원본은 수정하지 않는다. 내려받은 사본을 Git 체크아웃 밖에 두고 `workout-mcp/`에서 실행한다.

```sh
python -m scripts.import_drive plan ~/Downloads/workout_log.xlsm /tmp/workout-plan.json   # 읽기만, DB 접속 없음
DATABASE_URL=... python -m scripts.import_drive apply /tmp/workout-plan.json --owner-from-db
```

- `plan`은 표 범위(`WorkoutLogTable`)의 운동 칸만 읽는다. 중량 문구를 해석하지 못한 칸은 원문을 보존한 채 중량을 비우고 `note`를 남긴다. 반복수를 해석하지 못한 칸은 제외 목록으로 보고한다. 같은 날짜에 같은 종목이 두 번 있으면 중단한다.
- `apply`는 한 트랜잭션에서 실행한다. 같은 계정·날짜·종목에 같은 기록이 이미 있으면 건너뛰고, 내용이 다르면 아무것도 바꾸지 않고 중단한다. 다시 실행해도 결과가 같다.
- 계정은 `--owner-from-db`(DB에 계정이 정확히 하나일 때) 또는 `--issuer <발급자> --subject <사용자 ID>`로 지정한다.

### 레거시: Drive 엑셀 모드

처음에는 Mac 로컬 서버가 Drive의 `workout_log.xlsm`에 직접 기록했다. 지금은 운영에서 쓰지 않으며, 엑셀 읽기는 이관 스크립트가, 로컬 모드는 일부 테스트와 위젯 미리보기가 쓴다. 자세한 내용은 [docs/legacy-drive.md](docs/legacy-drive.md).

## 검증 결과

구현 확인 기준은 `18f39d2d7c3b1e40fa58050ac2d792b632593f3f`다.

| 구분 | 확인 결과 |
| --- | --- |
| 기준 브랜치 CI | 격리 PostgreSQL과 Chromium으로 `python -m pytest -q tests`를 실행해 테스트 43개와 서브테스트 27개가 통과했다. API, 토큰 범위, 계정 격리와 합성 위젯을 검사했다. [Workout CI](https://github.com/hos0ek71/my_skills/actions/runs/46829638242/job/143283209307) |
| 이번 로컬 검사 | 앱 소스, 설정, 테스트 기대값에 README를 대조했다. README 목차·링크·Mermaid 검사 기록은 작업 PR에서 확인할 수 있다. |
| 미검증 | 이 작업에서는 운영 Vercel·Clerk·Neon 연결, 실제 ChatGPT 위젯·Work 호스트, Drive 이관을 실행하지 않았다. |

<a name="보안"></a>

## 보안 및 한계

- **ChatGPT 요청**: RS256 JWT 서명, `iss`, `aud`(리소스 주소), `exp`, `sub`, `profile` 범위를 검사한다. 없거나 틀리면 401과 보호 자원 메타데이터 주소를 돌려준다. 허용 Host는 배포 주소, 허용 Origin은 `https://chatgpt.com`이다. `/mcp` 응답은 캐시하지 않는다.
- **웹앱 요청**: Clerk 세션 토큰의 RS256 서명, `iss`, `exp`·`nbf`, `azp`(이 사이트 출처)를 검사하고 `sts: pending` 세션을 거부한다. 요청 Origin도 확인한다. ChatGPT용 토큰이나 다른 사이트 토큰은 받지 않는다. `/app`은 다른 사이트의 iframe에 넣을 수 없다.
- **계정 분리**: 모든 조회·저장에 owner 조건이 붙는다.
- **가입**: Clerk Access mode는 Invite-only다.
- 운영 DB에는 실제 기록이 있다. 테스트는 `WORKOUT_TEST_POSTGRES_DSN`의 별도 DB에서만 한다.

### 운영과 비용 (2026-11 기준)

아래 수치는 기존 문서에 기록된 2026년 11월의 운영 참고치다. 이 작업에서 현재 플랜이나 사용량은 확인하지 않았다.

- **Vercel Hobby**: 개인·비상업 용도. 한도를 넘으면 결제되지 않고 팀 전체가 일시 정지된다. 주요 한도는 월 Active CPU 4시간, 요청 100만 회. 운동 1회(5종목)는 요청 약 100회, CPU 수 초 수준이다.
- **Neon Free**: 프로젝트당 월 100 CU-시간, 저장 1 GB, 전송 5 GB. 5분 동안 요청이 없으면 자동으로 멈춘다.
- **Clerk 개발 인스턴스**: 사용자 100명, 인증 메일 월 100통 제한. 로그인 화면에 Development mode가 표시된다. 상품화하려면 운영 인스턴스와 도메인이 필요하다.

<a name="남은-일"></a>

## 개발 로드맵

| 상태 | 내용 |
| --- | --- |
| 구현 완료 | ChatGPT와 브라우저의 공용 화면, 계정별 초안·기록·루틴, 확인 후 저장, 종목별 점진적 과부하 분석, 루틴 변경 대화, Drive 이관 도구. 저장소 보안 워크플로우에 Chromium UI 테스트를 포함한 Workout 회귀와 정기 실행 일정이 정의되어 있다. [보안 워크플로우](../.github/workflows/security.yml) |
| 승인된 계획 | 기준 커밋에서 별도 승인된 후속 기능 계획을 확인하지 못했다. |
| 미확정 제안 | 웹 루틴 편집, 기존 기록 수정, 말로 기록하기, 로그인 화면 한국어화와 Clerk 앱 이름 정리, 운영 인스턴스·도메인·플랜 검토, 앱 내 계정 삭제, Git 연동 자동 배포와 운영 프로젝트 이름 정리. 기존 UI 정기 실행 제안은 현재 워크플로우에 일정이 정의되어 있으며 기준 시점의 예약 실행 결과는 확인되지 않았다. |

### 참고

- https://developers.openai.com/plugins/build/app-quickstart
- https://developers.openai.com/plugins/build/chatgpt-ui
- https://clerk.com/docs/quickstarts/javascript
- https://clerk.com/docs/guides/sessions/manual-jwt-verification
