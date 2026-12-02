# WO-RECOVERY-01 · Workout 운영 소스 복원

## 대상과 명세 확정

| 항목 | 값 |
| --- | --- |
| 작업 ID | WO-RECOVERY-01 |
| 저장소 및 대상 브랜치 | `hos0ek71/my_skills`의 `main` |
| 작업 기준 커밋 SHA | `1ec0666105c43b15fade5dea7fc122dbe7633704`. 작업 시작 시 `git fetch origin main`으로 확인했다. [PR #6](https://github.com/hos0ek71/my_skills/pull/6) 병합을 포함한다. |
| 원본 커밋과 트리 | `f8cfa35b9243d9a8166d2919a84fbf8a6fd9fb1e`, 부모 `daa536c81fdec66d4277dc94882075942aad681b`, `workout-mcp` 트리 `8e14710ce6070b50a25774e673a7a9d849cf42d9` |
| 작업 브랜치 | 사용자 승인 후 `dev/workout-production-source-recovery` |
| 요청 및 승인 상태 | [Issue #7](https://github.com/hos0ek71/my_skills/issues/7) 및 원본 복원 요청. 이 명세 제시 후 사용자가 “진행해”라고 구현 및 PR 제출을 승인했다. |
| 승인된 명세 확정 SHA | 승인 근거를 반영한 이 명세의 커밋 SHA를 PR에 기록한다. |

## 목표와 현재 문제

- Vercel에서 제공하는 종목별 점진적 과부하 조회를 `main`으로 복원한다. 현재 `main`에는 `backend/progress.py`, `get_progress` 등록, 종목별 분석 UI가 없다.
- 보관 저장소의 작업 브랜치에서 2026-11-28 16:17:08 KST 원본 커밋을 찾았다. 원본의 Workout 추적 파일 36개의 경로·모드·Git 객체가 당시 작업 트리의 보존된 인덱스와 일치했다. 작업 기록에서도 같은 SHA를 확인한 직후 16:18 운영 배포 명령이 실행됐다. 이 커밋이 현재 저장소 `main`에 반영되지 않은 경위는 확인되지 않았다. PR #6 변경에는 해당 기능을 삭제한 내역이 없다.
- Vercel 배포 메타데이터에서 해당 16:18 KST 배포가 `production` 대상, `READY` 상태이며 조사 시점의 운영 도메인도 같은 배포를 가리키는 것을 확인했다. 배포 파일 목록 25개는 `src/` 24개와 `out/` 산출물 1개였다. 원본 커밋에서 꺼낸 원시 파일 바이트의 SHA-1은 24개 모두 Vercel의 파일 식별자와 일치했다. `vercel.json` 전체 응답과 분석 엔진·위젯·서비스·웹 라우팅 4개의 응답 앞 1,500바이트도 대조했다. 네 개의 긴 파일 본문 응답은 커넥터에서 잘렸으며, 온전한 바이트와 SHA-256은 확인한 Git 원본에서 확보했다. 이 검증 범위는 업로드 소스이며 빌드 산출물과 운영 런타임 동작은 포함하지 않는다.
- 배포 목록에 없는 추적 파일 12개는 `.gitignore`, 가져오기 스크립트 1개와 테스트 10개다. 이 파일들은 보관 커밋에서 확인했고 `tests/test_progress.py` SHA-256은 `18b72c2934f7b537d4a619091443cd29b3977fcbc4f8a91f7412ff5b27107753`이다.
- 배포 소스와 최신 `main`을 대조하면 14개가 동일하고 9개가 다르며 `backend/progress.py`가 누락돼 있다. 원본 커밋이 변경한 것은 소스·문서 8개와 테스트 3개다. `app.py`와 `requirements.txt`는 원본 기능 커밋의 변경 범위 밖이며 최신 `main`의 웹 세션 audience 검증과 해시 고정 의존성을 사용한다. `docs/legacy-drive.md`는 동일하다. [Workout 앱 설정](../../workout-mcp/app.py) · [잠금 파일](../../workout-mcp/requirements.txt)

### 배포 소스 전수 대조

표의 SHA-1은 배포 파일 식별자와 일치하는 원시 바이트 해시다. SHA-256은 원본 Git 파일에서 계산했다. 경로는 `workout-mcp/` 아래 기준이다.

| 경로 | SHA-1 | 원본 SHA-256 | 기준 main |
| --- | --- | --- | --- |
| `.vercelignore` | `32347567b48d7cf9a63f11abdd37660d4f0d530e` | `ccc0119b2b14c5945cbe3d6c60bf6a4b6c558b8e949547df4e4a8af28ffc3389` | 동일 |
| `README.md` | `d519d381293d0bfb9a093f26aa891c042ed69cfa` | `2418514c6867f6ce78d0f4f376d7ed93092a662b4188e3ac88a43605e9e07ae4` | 다름 |
| `app.py` | `8fe9e357e814b29e530be076c5d9a0f2ac08d0bd` | `0df6087dd9eafc7831009b8aa6494eaa16387112c81e0afe0ff51879590dea25` | 다름 |
| `backend/__init__.py` | `da39a3ee5e6b4b0d3255bfef95601890afd80709` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | 동일 |
| `backend/demo.py` | `406ebd1c3e78e66179d6439ac97b675da8beb12c` | `fe9e5540c4f29fa945a05e9e76c3a263a3f156966ff0413b6b5eec054d2ac1f0` | 동일 |
| `backend/entry.py` | `3a8a602e9c51f550590c78aeb78ef8fc50c6c871` | `9299441293060e38da40cfdbabfa16b3e51b3fd5ef6fc0fe607fe776e4a767cc` | 동일 |
| `backend/mcp_server.py` | `e223e1a70ee7058d9cb24764fe0ece063a7f4707` | `39875cf5ce2655201bcba777bb4645c45410341125ae3ddf2e00fcb0a749a3df` | 다름 |
| `backend/neon_service.py` | `2e9c5f957d80c012484c27537c161cd6eb84d612` | `8b8c9a769b47316e3f5083b8d94cee257812045419ef55abbd76b8a2e1de55b9` | 다름 |
| `backend/oauth.py` | `234d7dfb51b354bfc47954d2ade27d0db3329a7a` | `8343b78b7af989540ff9e61b0c2761bf47b2385f9fe55b07065eb04f4ec02096` | 동일 |
| `backend/postgres_store.py` | `f7e192f147336417da2067294f119b954c75d594` | `398d5b45f49390f6a3557f7df9de3294eda09ba67f3253e1acc7d47205c5d587` | 다름 |
| `backend/preview.py` | `41ae7dc6d2725e7f96453a9e820aa1751287f1e7` | `fdbf53647fba823ff7a1cccafeb17b52b019ac350afb10cc540e5eaafab92d90` | 동일 |
| `backend/progress.py` | `6acad7e591bc6a6fb3b3e5969df15a584deb1e7c` | `c591e371f3567df190fa56244811e34c039ce11b5d95318dc4937e2eed4868a9` | 없음 |
| `backend/routines.py` | `f9e37df7ed969be3d1121bd4d834c2d530e4f3ad` | `f2bffc720e83fbed284ace959121cbfe66b98017d9290aef775a6f4193820de6` | 동일 |
| `backend/service.py` | `1521dd7627d542391e7d9ab59dab96e27fb554d0` | `e05a6f3af74ad41407f9ccc2a38c0fe84c9693725e61e350f4c69827d8660649` | 동일 |
| `backend/web.py` | `8e8d6cd09454b242d489023fda683d919adcb928` | `aed4e10c4d195a86dbf5ac4f38fc5f1cf11ec6d399f4baec87300ea80eb58cfd` | 다름 |
| `backend/workbook.py` | `3445d4cb67053390a74681385d20b0d2666a427d` | `7b5651a12ce6a37c35c4e26d84a291015e0d0bd5a50b22ee37a2301444a3e069` | 동일 |
| `config/routines.json` | `90fcee176a91fb4c10bbf4eb94dfd1febe552b08` | `0dccd02cda959d98902205030da89732a1578c0ffb9134c988e937bed66ec5f1` | 동일 |
| `docs/legacy-drive.md` | `5e7d58cf348d37010ed04348aa5b25064dc770e0` | `e66cf0c9f6a36f7b9a868221de7c1d610ef57c8dbf96defe7d0ac4d724903d47` | 동일 |
| `frontend/apple-touch-icon.png` | `0015e3ec477948953d768d3a75b8da9f7645c7d3` | `bdba299530f900662214371c1c65a8f5e3a878952b3905fedc73fc7bef2047cc` | 동일 |
| `frontend/icon-512.png` | `07bd6e2691392eb909f531e473f70ce31f114835` | `937073a891ae3a973e31188c6a5950f122bb8bb52713084ba522a81c5f656918` | 동일 |
| `frontend/web-auth.js` | `798d18a1fa55ed0c7b50138df5b97c5fce1b7b55` | `d33ab17c517a89125004692e08113fbb3c712fac2b0b11c6e4ff00de7bac09b5` | 다름 |
| `frontend/widget.html` | `835fcce752cc4a4c93f162974e22458ed1c0802e` | `1db839d4a1163eaba1efd402675fb8162f9da8564ee4bae1fcc35be6f7a3fbd7` | 다름 |
| `requirements.txt` | `cdca527af8766525d35a040e47f62dec47a7a8b8` | `a3be1c3c1f99fb3e9b7a0d4fc933c1212a9094c344f3b7e8b2deaffbf9079ba6` | 다름 |
| `vercel.json` | `edf4448411a70e0be68a72a0ec5bb5269741132d` | `20cd8b1642efff94c866c7fddefd9ec74f486931da92906c8eb0c177db0a0f18` | 동일 |

## 범위와 영향

- [요구사항 INV-01~06, WO-01~03, SE-01](../REQUIREMENTS.md)과 [DEC-04](../DECISIONS.md)를 따른다. 관련 변경은 Workout의 조회·표시 코드, 테스트와 README에 한정한다. 다른 운영 기능의 누락을 발견하면 근거와 영향을 기록하고 범위 변경 승인을 받는다.
- 소스 적용 기준은 최신 `main`이다. 보관 저장소로부터 분석 엔진과 분석 전용 테스트를 가져오고, 양쪽에서 변경된 파일에는 원본의 조회·표시 변경만 적용한다. 기존 Git 이력, 저장 데이터와 DB 스키마, 환경변수, 인증 설정, 기존 저장 API와 의존성 잠금 파일을 유지한다. 사용자 승인 후 별도 브랜치에서 실패 테스트부터 작성한다.

### 통합 설계

1. **분석 엔진.** 원본 `backend/progress.py`와 `tests/test_progress.py`의 분석 사례를 복원한다. 동일 중량에서 목표 세트 총 반복수를 비교한다. 기존 중량에서 모든 목표 세트가 상단에 도달하고 새 중량에서 모두 하단 이상을 충족하면 증량 달성으로 표시한다. 기존 이력 부족·정체·하락·오래된 기록·구성 변경·혼합 단위·맨몸·추정 1RM 분기와 기준값을 그대로 사용한다.
2. **계정별 확정 기록.** `PostgresWorkoutStore.history(exercises)`는 기존 `owner_key()`와 바인드 파라미터로 호출자 계정과 종목을 제한한다. `workout_private_records`에서 날짜 오름차순으로 확정 기록을 읽는다. `NeonWorkoutService.routine()`은 그 이력으로 기존 최근 기록과 `goal` 의미를 유지하면서 종목별 `progress`를 추가한다. 이력 없음, 단일·혼합 중량과 최근 기록의 응답 호환성을 합성 데이터로 확인한다. [PostgreSQL 저장소](../../workout-mcp/backend/postgres_store.py) · [Neon 서비스](../../workout-mcp/backend/neon_service.py)
3. **조회 도구와 인증.** 호스팅 서비스가 제공하는 `get_progress(exercise?: str)`를 MCP에 읽기 전용 모델 호출 도구로, 웹에는 인증된 기존 `/api/tool`의 허용 목록 항목으로 복원한다. 인자가 없으면 현재 루틴의 `date`, `basis`, `groups`, `exercises` 및 종목별 `status/latest/spark`를 반환한다. 같은 이름이 여러 루틴에 있으면 원본처럼 처음 등장한 목표를 쓴다. 종목을 지정하면 `date`와 해당 종목의 `exercise.sessions` 상세를 반환하고, 현재 루틴에 없는 종목은 기존 오류 경로로 안내한다. 두 채널의 기존 인증과 동일 owner 산출을 재사용하고 조회 중 행·초안 revision·토큰의 변경이 없는지 검증한다. [MCP 도구](../../workout-mcp/backend/mcp_server.py) · [웹 라우팅](../../workout-mcp/backend/web.py)
4. **운동 카드와 상세 화면.** 공용 위젯에 원본 종목 배지·스파크라인, 루틴 선택 화면의 진행 상황 목록, 종목별 그래프와 기록표를 적용한다. 선택 화면으로 돌아갈 때 기존 `back`의 `flush()`와 오류 복구가 먼저 끝나야 진행 상황을 열 수 있다. 진행 상황 열기·상세·뒤로 동작은 읽기 전용이며 초안·토큰을 직접 수정하지 않는다. 로그아웃 시 기존 보호 화면과 함께 진행 상황 화면을 숨기고, `get_progress`를 제공하지 않는 서비스 모드에서는 조회 진입점을 노출하지 않는다. [공용 위젯](../../workout-mcp/frontend/widget.html) · [웹 인증 표시](../../workout-mcp/frontend/web-auth.js)
5. **PR #6 보호 경계.** 현재 위젯의 `mergeDraftWithPlan()`, `flush()`와 revision·동일 요청 재시도, `activeRecords()`, `payload()`, `textSummary(true)`의 동작을 유지한다. 분석은 확정 기록으로만 계산하며 초안의 활성·비활성 세트, 세트 ID, 메모와 제거 종목 복원에 관여하지 않는다. 미리보기 앞뒤 활성 종목 순서 검증(P1-01), 계정·루틴 범위의 미확정 토큰 무효화와 완료 토큰 멱등성, revision 충돌 시 비활성 세트까지 포함한 클립보드·대체 복사(P1-02)를 유지한다. 분석값 추가가 활성 목록 변경 판단이나 초안 revision을 흔들지 않는지 검증한다. [WO-DRAFT-01](workout-draft-routine-sync.md) · [PR #6](https://github.com/hos0ek71/my_skills/pull/6)

구현과 PR 제출은 이 명세 승인 후 진행한다. main 병합, 운영 배포와 운영 DB 변경은 별도 승인 대상이다.

## 완료 기준

| ID | 관찰 가능한 완료 조건 | 필수 검증과 기대 결과 |
| --- | --- | --- |
| AC-01 | 원본과 배포 소스 및 main 대비 차이가 확인된다. | 원본 SHA·트리, Vercel 소스 24개 전수 해시, main 비교표를 근거로 PR에 기록한다. 업로드 소스 검증과 원인 추정을 구분한다. |
| AC-02 | 운영에 있었던 읽기 전용 `get_progress` 계약이 복원된다. | MCP 도구 목록·스키마·읽기 전용 속성과 같은 계정의 웹/MCP 전체·상세 응답을 합성 데이터로 대조한다. 미지원 모드에서 등록되지 않고 현재 루틴에 없는 종목이 거부되는지 확인한다. |
| AC-03 | 복원된 분석의 판정이 원본과 일치한다. | 원본 13개 분석 테스트를 포함해 같은 중량 반복수 증가, 기록 부족, 증량, 정체, 혼합 단위, 목표 세트 제외 등 기존 출력과 판정을 대조한다. |
| AC-04 | 카드, 진행 상황 목록, 상세 그래프가 동작하고 확정 기록이 계정별로 격리된다. | 393px 및 데스크톱 Chromium에서 카드·목록·상세·복귀를 확인한다. 격리 PostgreSQL에서 같은 발급자·사용자의 웹/MCP 이력을 대조하고 다른 계정·미인증 요청의 이력 접근을 차단하며 조회 후 저장 상태가 동일한지 확인한다. |
| AC-05 | WO-DRAFT-01의 13개 기준과 PR #6의 P1 두 건이 유지되고 전체 회귀·보안 검사가 통과한다. | 기존 64개 테스트와 27개 subtest를 포함해 전체를 실행한다. 진행 조회 전후 초안·revision, 충돌 시 전체 백업, 미리보기 경합, 토큰 무효화·멱등성을 확인하고 검사 SHA와 CI 결과를 기록한다. |
| AC-06 | 별도 PR에 근거와 리뷰 기록이 있다. | 기준·승인 명세·HEAD SHA, 변경 파일, 완료 기준별 증거, 미검증 항목과 독립 리뷰 결과를 기존 PR 양식에 남긴다. |

## 필수 테스트

| 범위 | 명령 또는 검증 방법 | 환경 및 픽스처 | 연결된 완료 기준 |
| --- | --- | --- | --- |
| 원본 근거 | 보관 커밋의 `git ls-tree`·`git show` 바이트와 Vercel 배포 파일 목록, `main`의 동일 경로를 대조한다. | 직접 확인 완료. 원본 SHA 및 전수 대조표 참조. | AC-01 |
| 구현 전 실패 재현 | 조회 도구·웹 응답과 진행 상황 화면을 기대하는 테스트부터 작성한다. `main`에서 조회 도구·UI 부재로 실패하는 것을 확인한 뒤 기능 코드를 적용한다. | 합성 루틴·확정 이력, 운영 인증정보 미사용. | AC-02, AC-04 |
| 분석·계약·계정 통합 | 원본 `test_progress.py`, `test_hosted_demo.py`, `test_routines.py`의 관련 검증을 가져오고 격리 환경에서 웹/MCP와 두 계정, 미인증 호출, 읽기 전용 여부를 확인한다. | 해시 잠금 의존성, 전용 `WORKOUT_TEST_POSTGRES_DSN`, 합성 Clerk·MCP 토큰과 확정 기록. | AC-02~04 |
| 브라우저 및 저장 경계 | Playwright Chromium 393px와 데스크톱에서 원본 화면을 복원하고, 초안 편집→루틴 선택→진행 상황→복귀와 충돌 시 이동 차단·백업을 확인한다. 기존 P1 테스트를 함께 실행한다. | Chromium과 합성 픽스처. 클립보드 성공·실패와 루틴 변경 시점별 경쟁 조건을 포함한다. | AC-04, AC-05 |
| 전체 회귀 | `workout-mcp/`에서 `python -m pytest -q tests`를 실행한다. | `requirements.txt` 및 `requirements-test.txt`의 해시 고정 의존성, 격리 PostgreSQL, Chromium. | AC-05 |
| 보안·CI·리뷰 | 루트에서 `./scripts/security-check.sh`와 `git diff --check`를 실행한다. `.github/workflows/security.yml`의 보안과 Workout 결과를 PR HEAD SHA와 대조하고 독립 리뷰에 같은 SHA와 증거를 제공한다. | 합성 자료만 있는 격리 환경 및 GitHub Actions. | AC-05, AC-06 |

기준 main의 보안 검사와 격리 PostgreSQL·Chromium Workout 작업은 GitHub Actions에서 성공했다. 복원 구현의 회귀·보안 검사는 승인 후 실행하며 실패·미실행·접근 불가를 각각 기록한다. [기준 SHA의 CI](https://github.com/hos0ek71/my_skills/actions/runs/46843483544) · [보안 워크플로우](../../.github/workflows/security.yml) · [공통 리뷰 정책](../REVIEW_POLICY.md)

## 승인 후 변경 기록

사용자 승인으로 위 범위와 완료 기준을 확정했다. 승인 이후 범위나 완료 기준이 달라지면 변경 이유, 영향과 사용자 확인 근거를 기록하고 PR에서 이전 명세 SHA와 새 명세 SHA를 연결한다.
