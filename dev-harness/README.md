# Development Harness 사용법

하네스는 승인본과 Git 객체를 비교하고 테스트를 재실행한다. 각 명령은 해당 관문의 판정과 근거를 출력한다. 독립 리뷰와 사용자의 병합 결정은 별도 단계다. [공통 정책](../docs/TEST_POLICY.md) · [DH-01 명세](../docs/tasks/dev-harness-foundation.md)

## 명령

Python 3.12와 Git을 사용한다. 테스트를 실행할 Python에는 기존 `workout-mcp/requirements-test.txt`의 잠금 의존성이 필요하다. `verify-review`는 GitHub CLI의 읽기 권한으로 PR, 리뷰, collaborator 권한, Actions 실행·job과 브랜치 정보를 조회한다.

```bash
base=30fad41213161c1423c699efc0e4ad24055cdc1d
spec=c7ecc943a4bc8b716c963fc2e1890e6e33e479e9
tests=989ddec0b917a62bc4da3eb798d792acba3e54c7
head=$(git rev-parse HEAD)
pins=(--repo . --task dev-harness-foundation --base "$base" --spec "$spec" --head "$head")
python dev-harness/cli.py validate-spec "${pins[@]}"
python dev-harness/cli.py verify-red "${pins[@]}" --tests "$tests"
python dev-harness/cli.py verify-green "${pins[@]}" --tests "$tests" --format markdown
python dev-harness/cli.py verify-review "${pins[@]}" --tests "$tests" --pr 23
```

종료 0은 명세 일치, 의도된 RED, BASELINE_PASS, GREEN 또는 검토 후보를 뜻한다. 1은 계약 위반·무효 RED·실패·변경 요청, 2는 잘못된 CLI 사용법, 3은 자료/권한 부족이다. Markdown과 JSON은 같은 판정을 표시한다.

## 작업 계약 작성

1. `docs/tasks/<task>.md`와 `<task>.tests.json`에 요구사항, 12개 범주 판정, 수행 동작·기대값과 영향 프로필을 기록한다. [스키마](templates/task.tests.schema.json)와 [예시](templates/task.tests.example.json)를 참고한다.
2. 같은 커밋의 `<task>.bindings.json`에 필수 TC마다 프로필, 저장소 기준 pytest 전체 nodeid, 의도한 AssertionError 메시지의 고정 첫 줄을 지정한다. 한 함수의 파라미터 전체를 명시한다. 예상 실패가 없는 기준 보호에는 빈 표식을 쓸 수 있다. 새 케이스의 기대값과 관찰 가능한 부작용은 사람이 승인한다. [실제 매핑](../docs/tasks/dev-harness-foundation.bindings.json)
3. 승인 spec 직후 테스트 전용 커밋을 만든다. 테스트 경로 밖의 제품 코드는 포함할 수 없다. 기준에서 이미 통과하는 테스트는 BASELINE_PASS다. 최종 검증은 같은 테스트를 다시 재생하고 HEAD의 전체 영향 프로필을 실행한다. 테스트 소스가 달라지면 새 재현 커밋과 승인 근거를 준비한다.
4. 과거 필수 테스트의 정당한 대체는 새 계약의 `replacements`에 `{"기존 nodeid":{"node":"새 필수 nodeid","reason":"동등성을 확인한 근거"}}`로 고정한다. 전체 실행에서 새 테스트도 통과해야 한다. 이름이 없는 합성 결과, 이전 JUnit 파일, 수동 PASS JSON을 입력받는 옵션은 없다.

## 실행과 격리

| 프로필 | 로컬 하네스의 수집·실행 범위 | 기존 검사와 연결 |
|---|---|---|
| harness_self | dev-harness/tests 전체 | Development harness |
| workout | workout-mcp/tests 전체, 모듈 디렉터리에서 pytest | Workout with isolated PostgreSQL |
| job_search_mcp | job-serch/mcp_server | Job search MCP offline tests |
| job_search_harness | harness/tests, new-job-list-csv/tests, rank-companies/tests | job-serch harness contract tests |
| job_pipeline / job_motivation | 기존 Pipeline tests / plugins/tests | Web workflow, legacy regression and ZIP |
| launcher | job-serch/launcher_tests | 기존 런처 구문·shellcheck CI |
| security | security의 Python 테스트와 현재 GitHub 보안 job | Security checks, 기존 스캐너는 기존 workflow에서 실행 |
| documents | base..head의 git diff --check | 링크·의미 등 문서 assertion은 실제 테스트에 매핑 |

pytest는 기존 unittest 클래스도 수집한다. 각 실행은 별도 Git 스냅샷·임시 홈·실행 ID와 새 JUnit 파일을 사용한다. 테스트 ID, setup/call/teardown, 종료 코드와 JUnit을 대조한다. 이전 명세가 없는 모듈도 기준 커밋에서 전체 수집 후 후보 실행과 비교한다. 보안 스캐너와 기존 제품 CI의 고유 단계는 최종 리뷰에서 GitHub 메타데이터로 확인한다.

macOS에서 테스트 하위 프로세스는 OS 샌드박스 안에서 임시 디렉터리에만 쓸 수 있다. Linux에서는 비밀과 홈·Docker 소켓을 마운트하지 않은 일회용 컨테이너와 `--network none`을 사용한다. 워크플로의 `docker run`과 같은 읽기 전용 마운트 및 권한을 사용한다. Workout에는 컨테이너 내부에서 새로 초기화한 PostgreSQL과 Chromium이 필요하다. 허용 DSN은 `postgresql://postgres@127.0.0.1:<port>/postgres`이다. 주소 패턴만으로 데이터의 소유권을 증명할 수 없으므로 일회용 DB를 실행자가 준비한다. 스크립트와 테스트를 확인한 로컬 재현과 비밀 없는 CI 실행을 구분한다.

## 리뷰 원장과 CI

구현자가 보고한 SHA를 현재 GitHub PR의 base/head와 대조한다. 지정된 workflow 경로, 이벤트, 저장소, PR 번호, base/head 쌍, 최신 run·attempt, job 이름·ID와 성공 상태를 확인한다. merge commit 증거의 부모는 정확히 base/head여야 한다. 검사 정책 workflow 자체가 바뀌면 자동 승인할 수 없다. 새 필수 체크가 추가되었거나 현재 GitHub 정보를 읽지 못하면 확인이 필요하다.

권한 있는 독립 검토자가 제출하는 **GitHub PR 리뷰** 끝에 다음 레코드를 붙인다. GitHub가 기록한 reviewed commit과 작성자를 사용한다. 최초/추가 관찰은 같은 finding ID로 누적한다. 개인정보는 리뷰 본문에도 기록하지 않는다. 고칠 항목이 없는 승인 리뷰는 두 배열을 비운다.

````text
dh-review-v1
```json
{"spec":"<40자리 승인 SHA>","findings":[{"id":"DH-P1-1","severity":"P1","ac":"AC-3","location":"dev-harness/test_gate.py:1","condition":"필수 사례 누락","impact":"잘못된 통과","evidence":"고정 합성 fixture","node":"dev-harness/tests/test_test_gate.py::test_identity"}],"resolved":[]}
```
````

해결 리뷰는 `resolved`에 `{"id":"DH-P1-1","fix":"<수정 SHA>","nodes":["<전체 재현 nodeid>"]}`를 추가한다. 열린 P0/P1은 후속 리뷰에서 생략해도 보존한다. 원본 리뷰 ID로 발생 조건·영향·코드 위치를 열람할 수 있다. 보고서는 정제한 ID와 관찰 지문만 담는다. GitHub 계정 권한과 실제 리뷰 상태를 검증하며 동일 계정인 구현자와 리뷰어의 별도 AI 세션 여부는 사람이 확인해야 한다. GitHub에서 관리자에 의해 삭제되거나 수정된 원본의 독립적인 영구 백업은 제공하지 않는다.

PR #23은 base에 실행기가 없는 부트스트랩이다. CI가 HEAD에서 가져온 실행기로 자가 검증했다는 사실을 요약에 표시한다. 도입 이후 새 작업은 저장소 소유자가 PR 댓글 한 줄에 `dh-spec-v1 <task> <spec SHA> <tests SHA>`로 핀을 지정한다. 이는 CI 입력을 고정하는 절차다. 직접 실행한 명령에 넘긴 SHA나 댓글만으로 독립 리뷰가 성립하지 않는다. 기존 PR은 #23의 실제 병합 시간과 PR 개설 시각을 대조한다. 검증기·계약 정책은 해당 PR의 base에서 읽고 후보 코드는 오프라인 컨테이너에서 실행한다.

기존 GitHub 보안 및 제품 검사와 개발 하네스 결과를 함께 확인한다. 출력된 실행 증거는 CI에 7일간 보존한다. 자체 테스트·실행 증거가 녹색이어도 보호 규칙 변경·독립 승인·병합은 별도 결정이다.
