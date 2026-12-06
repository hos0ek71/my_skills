# Workout 모바일

Flutter로 운동을 선택하고 세트별 기록을 입력하는 iOS·Android 개발 앱이다. 첫 화면에서 마지막 운동 날짜를 확인하고 루틴을 선택한다. 합성 서버가 꺼져 있으면 화면의 **다시 연결** 버튼으로 재시도할 수 있다.

| 화면 | 연결된 기능 |
|---|---|
| 기록 | 기구별 이전 기록과 오늘 목표, 날짜·세트 입력, 초안 저장·복원, 저장 검증, 사용자 확인 후 기록 |
| 진행 | 종목·기구별 Python 과부하 판정, 중량·반복수·운동량 추이와 최근 세션 |
| 루틴 | 기존 MCP 서비스의 루틴 조회·편집 제안·승인, 이전 버전 조회·복원 |
| 점검 | PR #22의 Python 분석, 여섯 축의 결과·근거, 후보 선택, 최종 미리보기·승인·취소 |
| AI 채팅 | 합성 질문에 대한 고정 도구 호출 계획과 실제 Python 도구 실행. 화면에 합성 모드를 표시한다. |

## 실행 환경

Flutter stable **3.50.2**와 포함된 Dart **3.14.2**를 사용한다. Android는 JDK 21, SDK 36 및 Android 에뮬레이터, iOS는 macOS와 Xcode 및 iPhone 시뮬레이터가 필요하다. 저장소의 Android·iOS 호스트와 패키지 잠금 파일을 사용한다.

새 머신에서는 Flutter SDK [설치 안내](https://docs.flutter.dev/install)에 따라 개발 도구를 준비한 뒤 저장소 밖에 고정 버전을 설치한다. Android Studio의 SDK Manager에서 Android 36을 설치하거나 Xcode에서 iOS 시뮬레이터 런타임을 설치하고 `flutter doctor -v`로 필요한 대상의 상태를 확인한다.

```sh
git clone --depth 1 --branch 3.50.2 https://github.com/flutter/flutter.git "$HOME/flutter-3.50.2"
export PATH="$HOME/flutter-3.50.2/bin:$PATH"
flutter --version
flutter doctor -v
```

합성 어댑터는 Python 3.12로 기존 Workout 서비스를 호출한다. 시작할 때 일반 사용자 권한으로 임시 PostgreSQL 클러스터에 합성 루틴과 운동 이력을 생성한다. 클러스터는 전용 Unix 소켓에서 실행되며 어댑터를 정상 종료하면 삭제된다. 초안은 같은 어댑터가 실행되는 동안 앱을 다시 열어도 복원된다. 개발 머신에는 PostgreSQL 서버 도구인 `pg_config`, `initdb`, `pg_ctl`이 필요하다.

### 1. 합성 어댑터 실행

준비된 Codex 환경에서는 첫 터미널에서 다음을 실행한다.

```sh
cd /workspace/my_skills/workout-mobile
/workspace/.venvs/my_skills-workout/bin/python -m dev.server --review --chat
```

다른 개발 머신에서는 저장소 루트에서 가상환경을 만들고 같은 어댑터를 실행한다.

```sh
python3.12 -m venv workout-mobile/.venv
. workout-mobile/.venv/bin/activate
python -m pip install --require-hashes -r workout-mcp/requirements.txt -r workout-mcp/requirements-test.txt
cd workout-mobile
python -m dev.server --review --chat
```

`--review`와 `--chat`은 각각 점검과 합성 채팅을 활성화한다. 옵션을 생략하면 운동 기록·진행·루틴 관리만 사용할 수 있다. `curl -fsS http://127.0.0.1:8765/dev/status`에서 `synthetic`이 `true`인지 확인한다. 기존 앱 계정, 연결 문자열, API 키는 필요하지 않다.

### 2. Flutter 앱 실행

다른 터미널에서 실행한다. Codex 환경에서 먼저 `source /workspace/.toolchains/workout-mobile-env.sh`로 SDK와 Java 경로를 설정한다.

```sh
cd workout-mobile  # 저장소 루트 기준
flutter pub get --enforce-lockfile
flutter devices
flutter run --debug -d <device-id>
```

Android 에뮬레이터의 기본 주소는 `http://10.0.2.2:8765`, iPhone 시뮬레이터는 `http://127.0.0.1:8765`이다. 앱과 어댑터를 같은 개발 머신에서 실행한다. 다른 포트를 쓸 때는 어댑터의 `--port`와 앱의 `--dart-define=WORKOUT_DEV_URL=http://127.0.0.1:8766`를 함께 변경한다. Android 에뮬레이터에서는 호스트에 맞춰 `10.0.2.2`를 사용한다.

**동작을 확인하는 예** · ‘가슴 · PUSH A’를 열어 첫 종목의 완료를 선택한다. ‘저장 검증 및 미리보기’에서 날짜·세트·중량을 확인한 뒤 ‘확인 · 운동 기록 저장’을 누른다. ‘진행’에서 해당 종목의 오늘 이력을 확인할 수 있다. 점검은 ‘PUSH B’, ‘근육 발달’, ‘가슴’을 선택하고 주간 계획에 PUSH B를 1회 넣어 변경 후보를 확인한다. 채팅 예시는 ‘PULL B 하이로우를 첫 번째로 옮겨 줘.’이다.

## 검증

`workout-mobile/`에서 실행한다. 마지막 기기 테스트는 **새로 시작한 합성 어댑터**에 실제 기록 한 건을 추가하므로 재실행할 때 어댑터도 재시작한다.

```sh
flutter analyze
flutter test --reporter expanded
python -m pytest -q dev/tests
flutter build apk --debug
flutter build ios --simulator --debug --no-codesign  # macOS
flutter test integration_test/workout_flow_test.dart -d <device-id>
```

Dart 테스트는 화면용 모의 응답과 오류·재시도를 검사한다. Python 어댑터 테스트는 임시 DB에서 기존 서비스의 실제 결과를 검사한다. 기기 통합 테스트는 같은 서버에 대해 Flutter 위젯을 조작하고, 미리보기 전후 및 승인 후 Python 서비스가 돌려주는 기록을 비교한다. 기존 Workout 전체 테스트와 보안 검사 결과, 기기별 실행 상태는 [진행 기록](../docs/tasks/evidence/wo-mobile-01/PROGRESS.md)에 기록한다.

기능 대응표, 검증 범주와 미검증 항목은 [이관 명세](../docs/tasks/wo-mobile-01.md)에서 확인할 수 있다. Flutter 화면·입력 상태는 `lib/features/`, 로컬 통신 경계는 `lib/core/`, 합성 서버는 `dev/`에 있다. 목표 계산·루틴 검증·변경 승인에는 기존 `workout-mcp/backend/` 구현을 사용한다.
