# WO-LAST-SESSION-01 · 루틴별 마지막 운동 날짜 표시

## 대상과 명세 확정

| 항목 | 값 |
|---|---|
| 작업 ID | `WO-LAST-SESSION-01` |
| 저장소 및 대상 브랜치 | `hos0ek71/my_skills`의 `main` |
| 요청에 명시된 조사 기준과 실제 작업 기준 | `384df940fab8dddfdfb7ce783efb9dc242571d13`. 시작 시 `git fetch origin main`, `git rev-parse origin/main`, `git ls-remote --heads origin main`으로 대조했고 같은 SHA를 확인했다. [PR #6](https://github.com/hos0ek71/my_skills/pull/6)과 [PR #8](https://github.com/hos0ek71/my_skills/pull/8)의 병합을 포함한다. |
| 작업 브랜치 | `dev/workout-routine-last-session`. Orca가 생성한 worktree에서 최신 `origin/main`을 기준으로 만들었다. |
| 요청과 승인 상태 | 사용자 디스패치 `WO-LAST-SESSION-01`. 사용자가 두 명세의 권장안을 확인하고 “승인할게”라고 답했다. 승인 범위는 아래 기능과 격리 검증, 별도 PR 제출이다. |
| 승인된 명세 확정 SHA | 이 승인 문구를 반영한 커밋의 SHA를 별도 PR에 기록한다. |

## 목표와 현재 문제

- 웹앱과 ChatGPT 위젯의 공용 루틴 선택 화면에서 운동 루틴 이름 바로 아래에 `오늘`, `어제` 또는 `N일 전`과 `마지막 운동: YYYY-MM-DD`를 표시한다. 기존 2열 버튼 순서와 `진행 상황 보기`를 유지한다. 393px와 데스크톱, 라이트·다크 모드에 적용하며 날짜와 경과 텍스트만 추가한다.
- 현재 `Service.open()`은 `mode`, `date`, `routines`의 `{id, label}`, `requested`를 반환한다. 호스팅된 `NeonWorkoutService`도 이를 상속하며 `routines()`는 로그인 계정의 현재 버전 또는 기본 루틴을 반환한다. 웹과 MCP는 각자의 인증 이후 같은 `service.open()`을 호출한다. [공통 서비스](../../workout-mcp/backend/service.py#L71) · [Neon 서비스](../../workout-mcp/backend/neon_service.py#L42) · [웹 호출](../../workout-mcp/backend/web.py#L97) · [MCP 도구](../../workout-mcp/backend/mcp_server.py#L62)
- `showChoices()`는 최초 응답에서 이름 버튼을 만들고 유효한 `requested`를 자동으로 연다. 웹은 로그인 준비 뒤 `open_workout`을 부르고, 위젯은 호스트의 `ui/notifications/tool-result`를 받는다. 편집 화면의 `back`과 진행 상황의 `progressBack`은 현재 선택 목록을 다시 노출한다. 확정 저장 뒤 `다른 루틴 기록하기`도 `back`을 호출한다. [공용 위젯](../../workout-mcp/frontend/widget.html#L15) · [진행 상황 복귀](../../workout-mcp/frontend/widget.html#L337) · [편집 복귀](../../workout-mcp/frontend/widget.html#L420) · [저장 완료](../../workout-mcp/frontend/widget.html#L495)
- 확정 저장은 종목마다 `workout_private_records`에 `payload.routine`과 사용자가 지정한 `workout_date`를 기록한다. 기본 키는 `(owner, workout_date, exercise)`다. 같은 날 동일 종목의 중복이나 값 충돌은 기존 저장 규칙이 처리한다. 진행 상황은 종목별 이력에서 계산하므로 루틴의 마지막 날짜에는 별도 루틴 ID 집계가 필요하다. [저장소 스키마](../../workout-mcp/backend/postgres_store.py#L48) · [이력과 확정 저장](../../workout-mcp/backend/postgres_store.py#L130) · [진행 상황 집계](../../workout-mcp/backend/neon_service.py#L79)

## 범위와 영향

- 승인 후 변경 후보는 `workout-mcp/backend/neon_service.py`, `backend/postgres_store.py`, `frontend/widget.html`, 필요 시 `frontend/web-auth.js`의 조회 응답 수명 관리와 관련 테스트다. `open_workout(routine?: str)`의 이름, 인자, 기존 응답 필드·의미, 위젯 URI, 읽기 전용 속성과 인증을 보존한다. 웹 `/api/tool`과 MCP의 기존 경로를 재사용한다. [요구사항 INV-01~06, WO-01~03, SE-01](../REQUIREMENTS.md) · [DEC-04](../DECISIONS.md)
- 이번 디스패치는 `docs/tasks/workout-routine-last-session.md` 한 파일에 한정된다. 기능·테스트 코드, 커밋·푸시·PR·병합, 운영 배포와 운영 DB 조회·변경은 승인 초안 제출의 범위 밖이다. 향후 기능 범위에서도 새 도구·라우트·DB 스키마·외부 API·의존성, 자동 추천·경고·AI·리디자인·배포 자동화·운영 데이터 정규화를 제외한다. 운영 배포, 운영 데이터 변경, `main` 병합은 별도 승인 사항이다.

### 조회와 기록 귀속

1. 호스팅된 `open_workout`에서 현재 계정의 루틴 목록을 한 번 읽어 순서대로 응답을 만들고 `exercises`가 있는 현재 ID를 수집한다. 기존 `owner_key()`가 검증된 `iss`와 `sub`에서 만든 owner를 사용한다. 운동 ID가 하나 이상이면 `workout_private_records`에 `SELECT routine, MAX(workout_date) … GROUP BY routine`으로 한 번 집계한다. `owner = %s`, `routine = ANY(%s)`, `workout_date <= %s`에 owner·ID 배열·서버 기준일을 바인딩한다. 현재 루틴 목록 조회는 기존 읽기 경로이며 집계는 루틴별 SQL 호출 없이 수행한다. 운동 ID가 없으면 집계를 생략한다. [계정 경계](../../workout-mcp/backend/postgres_store.py#L18) · [기존 바인딩 조회](../../workout-mcp/backend/postgres_store.py#L239)
2. `service.today()`가 산출하는 `Asia/Seoul` 날짜를 요청당 한 번 사용해 응답의 `date`, SQL 상한 및 날짜 차이를 맞춘다. 기준일과 최대 운동일의 달력 날짜 차이로 경과일을 계산한다. 확정 종목 한 행이면 충분하다. 초안 및 미확정 토큰 데이터는 별개 테이블에 있고 미래 날짜는 집계 조건으로 제외된다. 경과일의 입력은 서울 기준일과 확정 행의 `workout_date`다. [한국 기준일](../../workout-mcp/backend/service.py#L11) · [확정 저장 경로](../../workout-mcp/backend/postgres_store.py#L161)
3. 저장된 `routine` 문자열과 현재 ID의 정확한 일치를 사용한다. 루틴의 이름, 부위, 순서 또는 구성이 바뀌어도 같은 ID의 과거 기록은 이어진다. 새로운 ID는 그 ID로 귀속된 확정 기록부터 표시한다. 삭제된 ID는 현재 선택 목록에서 빠지고, 기존 ID를 복원한 경우 같은 ID의 이력을 다시 사용한다. 여러 루틴이 공유하는 종목의 기록은 저장 당시 ID 하나에만 귀속한다. [루틴 ID와 설정 변환](../../workout-mcp/backend/routines.py#L26)
4. Drive 이관기 `plan()`은 엑셀 C열의 행 단위 부위 `body`를 공백 제거 후 `routine`에 저장하고, 빈 값은 `drive-import`로 대체한다. `record.source`는 `drive-import`이며 L열 기록 종류는 `record.kind`에 따로 남는다. 엑셀 작성기는 C열에 부위를 쓰고 같은 날 다른 부위가 추가되면 줄바꿈으로 합칠 수 있다. 따라서 이관된 `routine`이 현재 ID와 글자까지 같아도 C열 값만으로 각 종목의 루틴을 입증할 수 없다. 권장안은 현 이관기 출처 행을 집계에서 제외하고 실제 루틴 ID를 명시적으로 저장한 것으로 확인된 행만 채택하는 것이다. 승인 시 `record->>'source' IS DISTINCT FROM 'drive-import'`로 이관 행을 집계에서 제외할 수 있다. 이관 자료에 정확한 ID를 증명하는 별도 근거가 제시되면 사용자 승인 뒤 이 명세에 반영한다. 이관 스크립트·원본·기존 행과 종목별 진행 상황에서의 기존 이관 기록 활용은 그대로 둔다. [이관 규약](../../workout-mcp/scripts/import_drive.py#L25) · [엑셀 C열 규약](../../workout-mcp/backend/workbook.py#L80)

### `open_workout` 응답과 부분 실패 권장안

호스팅 모드의 각 `routines` 항목에 아래 세 필드를 추가한다. `last_workout_date`는 ISO `YYYY-MM-DD` 또는 `null`, `days_since_last_workout`은 0 이상의 정수 또는 `null`, `last_workout_status`는 표의 상태값이다. `mode`, `date`, `routines`, `requested`와 각 루틴의 `id`, `label`은 기존 의미를 유지한다.

| 상태 | 응답의 날짜 필드 | 루틴 이름 아래 표시 |
|---|---|---|
| `recorded` | ISO 날짜, 경과일 | `오늘`(0), `어제`(1), `N일 전`(2 이상)과 `마지막 운동: YYYY-MM-DD` |
| `no_history` | `null`, `null` | `기록 없음`. 성공한 집계에서 해당 ID의 적격 기록이 없는 경우다. |
| `lookup_failed` | `null`, `null` | `조회 실패`. 현재 루틴 목록 확보 후 확정 기록 집계가 실패한 경우다. |
| `rest` | `null`, `null` | 보조 문구 없이 이름만 표시한다. 기본 `REST`와 현재 구성이 비어 있는 다른 휴식 루틴에 적용한다. |
| 미지원 | 세 필드 생략 | 기존 데모·Drive 응답과 이름 버튼을 사용한다. 이전 형식의 응답도 이 표시로 처리한다. |

- 현재 목록을 성공적으로 읽은 뒤 확정 기록 집계에서 DB 오류가 나면, 성공 응답 형태의 목록을 반환하되 운동 루틴 전체를 `lookup_failed`로 표시한다. 한 SQL의 성공 또는 실패가 운동 루틴 전체에 적용되고, 휴식 상태는 목록 구성으로 확정된다. 예상한 집계 DB 실패만 이 경로로 변환한다. 계정 식별 실패, 현재 루틴 목록 조회 실패 및 예상 밖의 오류는 기존 인증·도구 오류 경로를 따른다. 오류 응답과 기록용 로그에는 DB 상세·계정 식별자·토큰을 넣지 않는다. [저장소 오류 처리](../../workout-mcp/backend/postgres_store.py#L239) · [MCP 오류 래퍼](../../workout-mcp/backend/mcp_server.py#L27) · [웹 오류 래퍼](../../workout-mcp/backend/web.py#L136)

### 공용 위젯의 조회 시점과 상태 보호

1. 최초 진입은 웹 `open_workout` 또는 ChatGPT의 최초 도구 결과를 그대로 사용한다. `requested`는 최초 진입에서 유효한 ID일 때만 한 번 적용한다. 선택 목록을 다시 그리는 동작에서 자동 선택을 분리한다. 호스팅 모드에서는 편집 화면의 `back`과 진행 상황의 `progressBack`으로 돌아올 때 인자 없는 `open_workout`을 호출한다. 저장 완료 뒤 `다른 루틴 기록하기`도 이 경로로 조회하며 현재 저장 완료 화면과 `최근 기록 새로고침` 동작을 유지한다. 데모·Drive의 기존 탐색과 호출 패턴을 유지한다. [공용 위젯](../../workout-mcp/frontend/widget.html#L337) · [저장 완료 동작](../../workout-mcp/frontend/widget.html#L495)
2. `back`은 기존 `flush()`가 성공한 뒤에만 목록 복귀와 조회를 시작한다. 저장 충돌이나 실패 시 에디터, revision·재시도 큐 및 전체 복사 동작을 유지한다. 선택 목록을 갱신할 때 편집 상태·초안·토큰에 손대지 않는다. 에디터의 명시적인 날짜 전환을 유지하고, 호스팅 모드에서 새로 루틴을 열 때는 현재 `get_routine.date`를 사용해 이전 선택 화면의 날짜가 자정 이후에도 사용되는 일을 막는다. [초안 저장](../../workout-mcp/frontend/widget.html#L80) · [루틴 선택](../../workout-mcp/frontend/widget.html#L360)
3. 재조회가 시작되면 이전 날짜와 경과값을 숨기고 루틴 버튼과 진행 상황 버튼은 선택 가능하게 유지한다. 정상 응답이면 같은 계정의 최신 목록과 날짜를 표시한다. 재조회 전체가 실패하거나 시간 초과되면 같은 로그인 상태에서 이미 받은 루틴 이름과 휴식 여부를 사용해 목록을 열어 두고 운동 루틴에 `조회 실패`를 표시한다. 최초부터 루틴 목록을 확보하지 못했거나 인증이 실패한 경우에는 기존 오류·로그인 경로를 사용한다. 다음 정상 조회에서 날짜를 복구한다. 확정 성공 응답의 저장 날짜로 목록 값을 추정하지 않고 `MAX(workout_date)`를 다시 읽는다.
4. 응답은 요청 순서, 현재 화면 및 인증 상태가 모두 일치할 때만 목록에 적용한다. 더 새 요청, 다른 화면 진입, 로그아웃·계정 전환 전의 응답은 무효화한다. 유효한 요청의 401에만 기존 로그인 만료 처리를 적용한다. 웹에서는 `web-auth.js`의 화면 숨김, 같은 사용자 토큰 제한, 미저장 초안 복구 경계를 사용한다. 연속 계정 전환과 원래 계정 재로그인 시 선택 화면이면 다시 읽고 에디터라면 초안 복구가 우선한다. ChatGPT에서는 기존 부모·origin 검사와 RPC ID 매칭을 사용하며, 초기 도구 알림이 반복돼도 에디터와 `requested`를 다시 초기화하지 않는다. [웹 계정 보호](../../workout-mcp/frontend/web-auth.js#L23) · [위젯 RPC와 알림](../../workout-mcp/frontend/widget.html#L9)
5. 위젯 재조회는 기존 `tools/call`의 `open_workout`을 사용하는 안을 권장한다. 이 도구에는 `resourceUri`가 있고 가시성은 기본 앱·모델 설정을 따른다. 같은 앱 리소스를 반환하는 호출이 현재 호스트에서 위젯을 다시 생성하는지는 구현 검증 항목이다. 합성 MCP 호스트에서 같은 iframe의 RPC·반복 알림을 검사하고, 실제 ChatGPT 호스트의 재마운트 여부는 승인받은 격리 환경에서 별도로 검증한다. 실제 호스트에서 재마운트로 기존 편집·복구가 깨지면 해당 관찰을 기록하고 범위 변경 결정을 받는다. [도구 등록](../../workout-mcp/backend/mcp_server.py#L57) · [OpenAI 도구 메타데이터](https://developers.openai.com/plugins/reference) · [호스트의 UI 렌더링 안내](https://developers.openai.com/plugins/build/chatgpt-ui)

### 기존 계약과 병행 작업 접점

| 접점 | 보존 및 통합 시 대조할 계약 |
|---|---|
| PR #6 · `widget.html`, `service.py`, `postgres_store.py` | `mergeDraftWithPlan()`, `flush()`, revision 충돌·동일 스냅샷 재시도, 활성 종목 기준 미리보기·확정, 제거 종목·비활성 세트까지 포함하는 전체 백업, 루틴 변경에 따른 계정·루틴별 미확정 토큰 무효화와 완료 토큰 멱등성. [WO-DRAFT-01](workout-draft-routine-sync.md) |
| PR #8 · `neon_service.py`, `postgres_store.py`, `widget.html`, `web-auth.js` | `get_progress` 전체·상세 계약, 종목별 분석과 화면, 기존 owner 격리 및 연속 계정 전환·미저장 초안 복구. 루틴 날짜 조회는 `get_progress`의 종목별 이력·판정과 독립적이다. [WO-RECOVERY-01](workout-production-source-recovery.md) |
| 병행 루틴·기구 변형 작업 | 승인 후 시작 시 `origin/main`은 `384df940fab8dddfdfb7ce783efb9dc242571d13`이었다. 기구 기능이 먼저 `main`에 병합된 경우에 한해 그 커밋과 기구 명세를 대조해 두 확정 테이블의 날짜를 호환 집계한다. 접점은 `routines()`의 ID·순서와 `exercises`, 확정 기록의 `routine` 귀속, 공용 선택 화면·테스트다. |

### 승인된 결정

| 항목 | 결정 |
|---|---|
| 호스팅 응답 | `open_workout`의 `structuredContent`에 날짜·경과일·상태를 루틴별로 추가한다. 웹·MCP가 같은 결과를 쓰고 MCP에서 모델도 새 필드를 볼 수 있다. 데모·Drive는 기존 응답을 보존한다. |
| Drive 이관 | 현재 ID와 글자가 같아도 C열 부위 값으로만 저장된 이관 행은 제외한다. |
| 휴식과 저장 완료 | 빈 `exercises`를 휴식으로 정의하는 현재 계약을 적용한다. 저장 완료 화면에서는 기존 복귀 버튼을 눌렀을 때 갱신한다. [루틴 도구 설명](../../workout-mcp/backend/mcp_server.py#L128) |
| ChatGPT 호스트 | 합성 웹·MCP 호스트로 검증한다. 실제 ChatGPT에서는 승인된 격리 앱·계정이 있을 때만 프레임 유지와 선택 복귀를 확인한다. 해당 환경이 없으면 실제 호스트 검증을 미검증으로 기록한다. |

## 완료 기준

| ID | 관찰 가능한 완료 조건 | 필수 테스트 또는 확인 방법 | 기대 결과 |
|---|---|---|---|
| AC-01 | 현재 루틴별 마지막 운동 날짜가 정확하다. | 격리 PostgreSQL에 두 루틴의 여러 날·여러 종목과 완료 종목이 하나뿐인 최신 날짜를 만든다. 집계 쿼리 수와 바인딩을 대조한다. | 각 ID에 최대 날짜 하나를 ISO로 반환한다. 확정 기록 집계 SQL은 응답당 한 번이다. |
| AC-02 | 한국 달력 기준으로 날짜와 경과가 맞다. | UTC 날짜가 그대로인 서울 자정 전후, 월말·연말을 고정 시간으로 검증하고 Chromium의 브라우저 시간대를 달리한다. | `오늘`, `어제`, `N일 전`과 절대 날짜가 서버 기준에서 일치한다. |
| AC-03 | 초안·미확정 토큰·미래 날짜는 집계에서 제외된다. | 유효 확정일 이후의 초안·미확정 토큰과 미래 확정 행을 각각 넣는다. | 기준일까지의 마지막 확정 날짜를 반환하며 적격 기록이 전혀 없으면 `기록 없음`이다. |
| AC-04 | 기록 없음·조회 실패·휴식·미지원을 구분하고 선택할 수 있다. | 정상 빈 집계, 목록 성공 후 집계 오류, 목록 자체 오류, 기본·사용자 휴식, 데모·Drive 응답을 검증한다. | 집계 오류 때 운동 루틴에 `조회 실패`, 정상 무기록에는 `기록 없음`이 표시된다. 휴식과 미지원에는 보조 문구가 없고 집계 오류 중에도 기존 선택을 사용할 수 있다. 목록·인증 오류는 기존 경로로 처리한다. |
| AC-05 | 확정 저장과 선택 화면 복귀 뒤 최신 값이 표시된다. | 오늘 기록 확정과 과거 날짜 입력을 각각 저장해 복귀하고, 더 최신 기록이 이미 있는 경우 및 진행 상황에서 복귀하는 동안 다른 화면에서 새로 저장한 경우를 검증한다. | 성공한 확정 뒤 다시 읽은 최대 운동일을 표시한다. 더 오래된 기록 저장이나 토큰 재시도로 날짜가 뒤로 가거나 중복되지 않는다. |
| AC-06 | 루틴 ID와 이관 증거에 따라 이력이 유지된다. | 동일 종목을 공유하는 루틴, 이름·구성을 바꾼 같은 ID, 새 ID, 이관 부위·누락 값·ID와 우연히 같은 C열 값, 기존 ID 복원을 합성한다. | 동일 ID만 이력이 이어지고 새 ID는 귀속된 기록만 표시한다. 모호한 이관 행은 집계에서 제외된다. |
| AC-07 | 인증, 데이터 격리와 기존 계약을 보존한다. | 격리 PostgreSQL의 서로 다른 두 계정에 같은 ID와 다른 기록을 넣고 같은 계정의 웹·MCP 결과를 대조한다. 미인증·타 계정 접근 및 집계 전후 행·revision·확인 토큰·루틴 버전을 비교한다. | 같은 계정의 두 채널이 같은 값을 반환하고 다른 계정 데이터는 보이지 않는다. 미인증 접근을 차단하고 조회는 저장 상태에 영향을 주지 않는다. |
| AC-08 | 두 폭·두 모드에서 공용 화면과 회귀가 검증된다. | 393px·1280px 및 라이트·다크 Chromium에서 합성 웹과 MCP 호스트를 검사한다. 지연·역순 응답, 중복 `requested`, 재조회 실패 후 복구, 편집 중 응답, `flush()` 오류, revision 충돌, 계정 전환 뒤의 지연된 200·401 및 초안 복구, 진행 화면 왕복을 재현한다. | 기존 2열 순서·버튼 및 날짜가 겹치거나 잘리지 않는다. 늦은 응답으로 계정 화면 상태가 바뀌지 않고 미저장 입력·비활성 세트 전체 백업과 진행 상황 계약을 보존한다. |

## 필수 테스트

| 범위 | 명령 또는 검증 방법 | 환경 및 픽스처 | 연결된 완료 기준 |
|---|---|---|---|
| 구현 전 실패 확인 | 먼저 서비스·격리 SQL·위젯 회귀 테스트를 작성한다. `workout-mcp/`에서 해당 테스트를 `python -m pytest -q tests/test_web.py tests/test_ui.py -k last_workout`처럼 선별 실행하고, 누락된 날짜 필드 또는 복귀 갱신으로 실패했음을 남긴 뒤 기능을 구현한다. | 기준 SHA, 고정 시간, 합성 루틴·기록, Chromium, 테스트용 DB. | AC-01~08 |
| 서비스·SQL·채널 통합 | `test_web.py`, `test_hosted_demo.py`, `test_neon_rules.py`, `test_routines.py`, `test_drive_import.py`의 기존 계약을 대조하고 새 집계의 바인딩·단일 호출·실패·두 채널의 실제 응답을 검사한다. `test_progress.py`의 기존 알고리즘 회귀도 실행한다. | 전용 임시 PostgreSQL과 `WORKOUT_TEST_POSTGRES_DSN`, 합성 Clerk·MCP 인증과 두 계정, 운영과 분리된 픽스처. | AC-01~07 |
| 브라우저 | `python -m playwright install chromium`으로 준비한 Chromium에서 `python -m pytest -q tests/test_ui.py`를 실행한다. 웹 인증 셸과 위젯 iframe의 JSON-RPC를 각각 검증한다. 같은 iframe이 두 번째 `open_workout` 결과를 반영하고 루틴 선택·호스트 중복 알림에서 요청·편집이 재시작되지 않는지 검사한다. 실제 ChatGPT 격리 호스트 증거는 해당 환경에서 별도로 수집한다. | 393px·1280px, 라이트·다크, 서울과 다른 브라우저 시간대, 합성 호스트·계정·오류·응답 순서. | AC-02, AC-04, AC-05, AC-08 |
| 전체 회귀 | `workout-mcp/`에서 `python -m pytest -q tests`. 요청 기준인 기존 85개 테스트와 27개 서브테스트 및 추가 테스트를 모두 실행한다. 기준 실행과 최종 실행의 실제 수, 실패·스킵과 이유를 기록한다. | Python 3.12, `requirements.txt`·`requirements-test.txt` 해시 잠금 설치, 격리 PostgreSQL과 Chromium. | AC-01~08 |
| 보안·CI·리뷰·제출 | 루트에서 `./scripts/security-check.sh`, `git diff --check` 실행. GitHub Actions `security.yml`의 보안·Workout 검사와 실제 검사 SHA를 최종 HEAD에 대조한다. PR 검사 SHA가 임시 병합 SHA이면 HEAD와의 관계를 함께 기록한다. 자체 리뷰에서 P0·P1과 AC를 점검하고 수정 뒤 관련 필수 검증을 다시 실행한다. 별도 PR에 기준 SHA·승인 명세 SHA·최종 HEAD, AC별 근거와 미검증 사항을 기록한다. | [CI 정의](../../.github/workflows/security.yml) · [리뷰 정책](../REVIEW_POLICY.md) · [PR 양식](../../.github/pull_request_template.md) | AC-01~08 |

이 초안에서 확인한 근거는 작업 기준 SHA와 소스·기존 테스트의 정적 조사다. 기능·테스트 코드와 PostgreSQL·Chromium 실행, 기능 변경 보안 검사, 새 PR의 CI는 사용자 승인 후 검증 항목이다. 실행 결과, 실패, 미실행, 접근 불가는 PR에 각각 기록한다.

## 승인 후 변경 기록

사용자 승인으로 위 범위와 완료 기준을 확정했다. 이후 범위나 완료 기준 변경이 필요하면 변경 전후·이유·계약 및 검증 영향·사용자 확인 근거를 기록한다. 최종 PR에는 작업 시작 SHA와 최종 검증 SHA 및 승인 명세 SHA를 연결한다.
