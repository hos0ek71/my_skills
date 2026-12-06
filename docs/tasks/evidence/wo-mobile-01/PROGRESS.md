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
