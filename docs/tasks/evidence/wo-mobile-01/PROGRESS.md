# WO-MOBILE-01 진행 기록

## 조사 및 기준선

- 2026-12-06, 로컬 HEAD 및 `git ls-remote --exit-code origin refs/heads/main` 결과는 `e234ddcead98c3fa4c068074f992e6ccf3b6d2e9`였다.
- Flutter 구현 전의 Python 기준선은 일회용 PostgreSQL 17.12, Python 3.12.14, Chromium을 사용한 `workout-mcp` 전체 pytest다. 앞선 환경 설정에서 313 passed, 135 subtests passed, 실패·스킵 0을 확인했다. 이것은 모바일 코드 실행 결과에 포함하지 않는다.
- 작업 명세·대응표·인수 조건을 [wo-mobile-01.md](../../wo-mobile-01.md)에 기록했다. 기존 Workout 범위의 [Python 계약](../../wo-mobile-01.tests.json)에는 12개 범주, 3개 AC 및 13개 필수 TC가 있고, [바인딩](../../wo-mobile-01.bindings.json)은 기존 함수의 전체 pytest nodeid를 가리킨다.
- 명세 파일에 대해 `dev-harness/spec_validator.py`의 `check_manifest`와 `check_bindings`를 호출해 구조 검사를 통과했다. 테스트 결과, RED/GREEN 재생, 승인 SHA 대조는 수행하지 않은 별도 절차다.

## 구현 단계

| 단계 | 완료 조건 | 시작 시 상태 |
|---|---|---|
| UI와 통신 기반 | 플랫폼 호스트, 테마, 개발 어댑터, M1·M9 | 구현 진행 |
| 운동 기록 | 루틴·날짜 선택과 세트 입력부터 미리보기·확정까지, M2~M5 | 구현 진행 |
| 루틴·진행 분석 | 변경·복원·승인과 기구별 차트, M6·M7 | 구현 진행 |
| 종합 점검·채팅 | 실제 Python 점검과 합성 채팅의 구분, M8·M9 | 구현 진행 |
| 모바일 품질·검증·제출 | 기기 통합·빌드, 회귀, 보안, 자체 리뷰 및 Draft PR, M10 | 실행 증거 수집 전 |

구현 파일과 검증 결과는 아래에 시간 순으로 추가한다. 새로운 세션은 현재 브랜치의 `git status`, `git log`, 이 문서의 마지막 실행 항목을 대조한 뒤 남은 검증부터 이어간다.

## 명세 시점의 Python 검증

작업 브랜치는 `feat/workout-mobile`이다. 명세 커밋 `d531ad14528c6bccb6cdc72f4b6cb87d6888db0b`에 대해 아래 명령을 실행해 `status=PASS`, 종료 0을 확인했다. 이 값은 로컬 Git 객체와 하네스 계약이 일치했다는 결과다.

```bash
base=e234ddcead98c3fa4c068074f992e6ccf3b6d2e9
spec=d531ad14528c6bccb6cdc72f4b6cb87d6888db0b
python3 dev-harness/cli.py validate-spec --repo . --task wo-mobile-01 \
  --base "$base" --spec "$spec" --head "$spec"
```

`wo-mobile-01.bindings.json`의 nodeid를 모두 선택하여 `pytest --collect-only -q`로 13개를 수집했다. 같은 선택 목록으로 일회용 PostgreSQL과 Python 3.12에서 `pytest -p no:cacheprovider -q`를 실행해 13 passed, 실패·스킵 0, 1.39초를 확인했다. 테스트용 DB는 명령 종료 시 중지·폐기했다. 구현 중인 모바일 디렉터리는 이 기준선 실행에 포함하지 않았다.

## 모바일 구현과 테스트 위치

Flutter의 입력·탐색과 실제 Python 계산을 확인할 수 있는 구현·검증 위치다. 각 테스트 파일의 존재와 실행 결과를 별도로 기록한다.

| 계약 | Flutter 구현 경로 (`workout-mobile/lib/`) | Dart 검증 파일 (`workout-mobile/`) | 실제 Python 연동 검증 (`workout-mobile/dev/tests/test_adapter.py`) |
|---|---|---|---|
| M1 진입·환경 격리 | `main.dart`, `core/workout_repository.dart` | `test/workout_repository_test.dart`, `integration_test/workout_flow_test.dart` | `test_local_boundaries_and_feature_flags` |
| M2 입력·기구·상태, M3 기구 이력 | `features/workout/workout_screen.dart`, `workout_draft.dart`, `features/progress/progress_screen.dart` | `test/workout_screen_test.dart`, `test/workout_draft_test.dart`, `test/progress_routines_test.dart` | `test_equipment_history_drafts_and_commit_are_separate` |
| M4 저장·중복, M5 초안 충돌·복구 | `features/workout/`, `core/workout_repository.dart` | `test/workout_draft_test.dart`, `test/workout_screen_test.dart`, `test/workout_repository_test.dart` | `test_draft_save_preview_confirmation_and_duplicate`, `test_closed_tool_surface_and_store_failure` |
| M6 버전·복원·승인 | `features/routines/routines_screen.dart`, `routine_editor.dart` | `test/progress_routines_test.dart` | `test_routine_restore_requires_current_version_and_preview` |
| M7 과부하와 차트 | `features/progress/progress_screen.dart`, `progress_chart.dart` | `test/progress_routines_test.dart` | 기구 이력 테스트와 기존 `workout-mcp/tests/test_progress.py` |
| M8 6축 점검 | `features/review/review_model.dart`, `review_screen.dart` | `test/review_test.dart` | `test_real_review_candidates_cancel_approve_and_replay` |
| M9 합성 채팅과 접근 제한 | `features/review/review_chat.dart`, `core/workout_repository.dart` | `test/review_test.dart`, `test/workout_repository_test.dart` | `test_chat_fixture_uses_real_reads_and_approval`, `test_local_boundaries_and_feature_flags` |
| M10 실제 기기 저장 경로 | `android/`, `ios/`, `lib/main.dart`, `dev/server.py` (앱 루트 기준) | `integration_test/workout_flow_test.dart` | 일회용 어댑터의 확정 이력 재조회 |

`dev/cluster.py`로 띄운 일회용 저장소의 도메인 계산·초안·확정·버전·6축 점검은 기존 Python 서비스가 처리한다. `dev/fixtures.py`의 채팅 플래너는 기존 합성 예문의 도구 호출을 선택한다. 이 경로의 도구 실행과 승인 결과는 Python 서비스의 결과이며, 자연어 생성 및 외부 모델 평가는 검증 대상 밖이다. 모의 Repository로 구동하는 Dart 테스트는 실제 HTTP 연결이나 기기별 빌드 검사를 대신하지 않는다.

## 보안 검사

2026-12-06 개발 브랜치의 작업 트리에서 기본 모드 `./scripts/security-check.sh`를 실행했다. 최초 검사에서는 Gitleaks가 새 Flutter 테스트의 합성 토큰 문자열을 탐지했고, pip-audit는 읽기 전용 홈의 캐시를 만들 수 없어 세 검사 모두 종료 1이었다. Gitleaks의 동일 설정으로 기준 커밋 `e234ddc`의 파일을 검사한 결과는 탐지 0건이었다. 테스트 입력을 실행 시 생성하도록 수정했고, pip-audit의 캐시를 사용자 소유 디렉터리로 지정했다.

```bash
export PATH="/workspace/.toolchains/wo-mobile-security:/workspace/.venvs/wo-mobile-security/bin:$PATH"
export XDG_CACHE_HOME=/workspace/.toolchains/wo-mobile-security/cache
export PIP_CACHE_DIR="$XDG_CACHE_HOME/pip"
PYTHONDONTWRITEBYTECODE=1 ./scripts/security-check.sh
bandit -q -l -l -r workout-mobile/dev
```

재실행에서 두 명령 모두 종료 0이었다. 기본 스크립트는 인덱스·작업 트리 Gitleaks와 개인정보 검사, 기존 Python Bandit, pip-audit 세 묶음, 라이선스 메타데이터, zizmor, MCP 인증·런처 계약과 ShellCheck를 통과했다. 별도 Bandit 검사에서는 개발 어댑터와 해당 테스트의 임시 경로 처리를 수정한 후 중간·높은 심각도 탐지가 0건이었다. 기본 모드의 검사 범위에 전체 Git 이력, 확장 Semgrep, Cisco YARA, TruffleHog는 포함되지 않는다. 최종 HEAD가 확정되면 그 커밋에서의 결과를 추가한다.

## 구현 및 자체 검토 결과

- `fca4b1165984ab1b723cc22f94bea5d617aaad06`에서 Android·iOS 호스트, Flutter UI와 개발 어댑터를 연결했다. `31c8ce9235a8520f67deffcb1c2958892a3ef86a`에서 진행 화면의 조회 실패·재시도 테스트를 확정했다. 사용법과 도구 버전은 [앱 README](../../../../workout-mobile/README.md)에 있다.
- M1–M5는 서버 연결 실패 후 재시도, 합성 서버 확인, 작은 화면, 빠른 입력·기구 변경, 임시 기록 충돌, 저장 응답 유실과 동일 토큰 재시도를 검사했다. 자체 검토에서 비동기 작업을 반환하는 `setState` 콜백을 발견해 연결 재시도와 진행 화면 새로고침을 수정했다. 화면 밖 항목을 누르던 테스트는 스크롤·포커스 처리를 바로잡았다.
- M6–M9는 루틴 편집·버전 복원, 진행 차트, 여섯 축 점검·수정 후보, 취소·승인, 채팅 도구 호출을 구현했다. 저장·분석은 기존 Python 서비스가 수행한다. 채팅의 자연어 해석은 기존 테스트 코퍼스의 고정 질문만 지원한다. 로그인, 영구 저장 정책, 외부 모델 및 배포는 후속 범위다.
- M10용 실제 어댑터 통합 테스트는 Flutter에서 운동 기록을 확정하고 같은 Python 서버에서 이력을 재조회한다. 독립적인 기기 재현을 위해 전용 GitHub Actions가 Android 에뮬레이터와 iPhone 시뮬레이터에서 이 테스트를 실행한다. [Draft PR #25와 검사 상태](https://github.com/hos0ek71/my_skills/pull/25/checks)

| 실행 | 결과 |
|---|---|
| Flutter 3.50.2 / Dart 3.14.2, `flutter precache --web --android`, `flutter pub get --enforce-lockfile` | 성공. 오프라인 잠금 파일 재사용 성공 |
| `flutter analyze --no-pub`, `flutter test --no-pub --reporter expanded` | 정적 분석 문제 0건. 단위·위젯 24개 통과 |
| 실제 웹 통합 테스트 | 저장소 밖 임시 Web 호스트에서 `flutter drive -d web-server`와 Chromium 156을 사용했다. 합성 서버 재시작 후 저장 전후 이력을 비교해 성공. `lib/`와 `integration_test/`가 `31c8ce9`와 동일한지 확인 |
| 작은 화면 및 조작 | 320×568에서 루틴 6개와 가로 넘침 없음. 375×812에서 반복수 연속 수정→미리보기→승인 후 실제 서버에 저장된 13/12/11회와 운동일이 일치했다. Web 테스트 호스트에는 로컬 한글 글꼴을 사용했다. |
| `flutter build apk --debug --no-pub` | 디버그 APK 생성, API 36, `dev.workout.mobile.MainActivity` 실행 진입점과 디버그 서명 무결성 확인 |
| `git diff --check e234ddc..HEAD` | 통과 |

## Python 기준 계약과 제출

명세 전용 커밋은 `d531ad14528c6bccb6cdc72f4b6cb87d6888db0b`다. 이 커밋의 직계 자식 `613ef957d4542e0d0428c634abc01677b375021a`에는 Python 응답의 실제 JSON 형식과 저장 경계를 확인하는 테스트 한 개만 추가했다. 이 기준 커밋에서 합성 PostgreSQL로 신규 테스트와 기존 계약 13개를 실행해 14개 모두 통과했다. 공개된 구현 이력을 보존한 채 두 변경을 작업 브랜치에서 합쳤다. 합친 검증 대상은 `eebd8949bd9fad47daaeb0b324933a9f9b762f4d`다.

기존 Development Harness는 PR 소유자 계약 핀을 확인하는 단계에서 `NEEDS_VERIFICATION`을 반환했다. 저장소 소유자가 명세와 테스트 커밋을 검토한 후 [PR #25](https://github.com/hos0ek71/my_skills/pull/25)에 다음 한 줄을 댓글로 등록하고 해당 검사를 다시 실행할 수 있다.

```text
dh-spec-v1 wo-mobile-01 d531ad14528c6bccb6cdc72f4b6cb87d6888db0b 613ef957d4542e0d0428c634abc01677b375021a
```

독립 리뷰와 병합 결정은 열려 있다. 후속 작업에서는 이 문서의 검증 SHA와 PR의 HEAD를 대조하고 기기별 검사와 기존 하네스의 결과를 각각 확인한다.

첫 GitHub 모바일 실행에서는 iOS 시뮬레이터 빌드와 Android APK 빌드가 모두 성공했다. Android 에뮬레이터 시작 시 SDK와 에뮬레이터가 서로 다른 AVD 등록 경로를 읽는 오류를 확인했다. CI가 같은 전용 디렉터리를 명시하고 생성된 기기를 확인한 후 부팅하도록 수정했다. 에뮬레이터·시뮬레이터 실행 결과는 PR의 최신 모바일 검사에서 확인한다. 로컬 모바일 홈의 버튼 모서리와 테두리는 기존 웹 디자인에 맞췄고, 이 변경 후에도 정적 분석과 Flutter 테스트 24개가 통과했다.
