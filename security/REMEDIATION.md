# 운영 설정 이전과 검사

1. 운영 저장소와 기존 Run, HTML, CSV, SQLite, Notion 및 운동 기록 원본을 현재 비공개 위치에 유지한다. 로컬 이력서 원본은 Git이 추적하지 않는 접근 제한 폴더에 보관한다.
2. `config/example.json`을 `~/.config/my-skiils/config.json`에 복사한 뒤 소유자는 자신으로, 권한은 `0600`으로 설정한다. 기존 Notion 지원 이력, 취업 기준과 프로젝트 데이터 소스의 하이픈 포함 UUID를 각 항목에 넣는다. 런처가 다른 위치를 사용해야 할 때는 `JOB_SEARCH_CONFIG_FILE`을 설정한다. 사용자 전용 환경에서 `JOB_SEARCH_NOTION_SOURCES`로 세 UUID의 JSON 객체를 지정할 수도 있다.
3. 이력서 플러그인에는 동일 설정의 `application_paths`를 개인 경로 대응표로 제공한다. 문서 작업 시 `JOB_APPLICATION_DOCUMENT_ROOT`를 승인된 작업 디렉터리로 지정하고, 원본과 출력 작업 폴더를 그 안에 배치한다. Jobstack 원본을 기존에 신뢰하고 설치한 경우 `JOBSTACK_HOME`으로 연결한다.
4. Secure MCP Tunnel은 `job-serch/start.sh`의 기존 직렬화된 stdio 프로필로 연결한다. 기존 Keychain 키를 사용한다. `--http`를 사용하는 별도 운영자만 네 가지 OAuth 설정 또는 격리 환경의 개발 토큰을 제공한다.
5. 운동 앱의 공개 자원 URL·issuer·DB 설정은 배포 비밀 설정에 둔다. 표준 Clerk 브라우저 세션에는 별도 audience를 설정할 필요가 없다. 커스텀 브라우저 세션 audience가 필요하면 `WORKOUT_CLERK_SESSION_AUDIENCE`를 MCP 리소스 audience와 다른 문자열로 지정한다. 브라우저가 로그인 세션을 받아 `sid`·`azp`가 포함된 Bearer 요청을 보내는지 스테이징에서 확인한다. `Origin`이 생략되는 일부 Clerk 흐름은 이 특정 웹 API 기준에 맞지 않을 수 있다.

## 검사 실행

Python 3.12 가상환경에서 `security/requirements.txt`와 두 MCP 서비스의 해시 잠금 파일을 설치한다. 문서 플러그인은 자체 환경에서 설치하고 기본 스크립트에서는 의존성 공지를 따로 조회한다. Node.js와 Gitleaks 8.30.1을 PATH에 둔다. 전체 모드는 TruffleHog 3.100.1 및 별도 환경의 Semgrep 1.187.0과 Cisco MCP Scanner 4.8.7을 추가한다. 기본과 quick 모드는 수정된 작업 트리와 Git Index를 독립적으로 검사한다. 작업 트리에는 무시 규칙에 해당하지 않는 새 파일이 포함된다. Index 스냅샷은 스테이징된 Git blob의 바이트를 사용한다. 각 스냅샷에 개인정보 검사와 Gitleaks를 실행한다.

```bash
./scripts/security-check.sh
./scripts/security-check.sh --quick
./scripts/security-check.sh --full
./scripts/security-check.sh --history
./scripts/security-check.sh --help
```

`PASS`는 실행한 검사의 통과, `FAIL`은 탐지 또는 실행 이상, `SKIPPED`는 모드에 따라 생략, `UNAVAILABLE`은 도구 또는 완전한 이력 범위의 부재를 뜻한다. `FALSE POSITIVE`는 검토한 합성 입력을 표시하며 검사 종료 코드는 유지한다. 종료 코드 0, 1, 2는 각각 선택한 검사 통과, 실패, 검사 불가를 뜻한다. 로컬 전체 이력 검사 전에 원격 브랜치, 태그, PR head를 가져오고 shallow 상태를 확인한다. TruffleHog는 별도 bare 사본의 참조를 검사하며 Gitleaks와 개인정보 검사는 로컬 reflog도 확인한다. 기본 PR 체크와 `Public release audit` Workflow를 분리했다. 심화 워크플로는 공개 준비 브랜치 push에서 실행되고, 기본 브랜치에 등록되면 수동 실행도 가능하다. 원격 heads, tags, 광고된 PR head를 전체 깊이로 가져온다. 스캔 결과 원문을 CI에 업로드하지 않는다.

GitHub 필수 체크 후보는 `Security checks`, `Workout with isolated PostgreSQL` 및 기존 기능 테스트다. PR과 Push에서 운영 Secret을 참조하지 않는다. 오탐 정리는 검사 도구·규칙·파일·근거·승인자·만료일과 함께 추적한다. 범용 규칙을 끄는 예외는 두지 않는다.

[Clerk 세션 토큰](https://clerk.com/docs/guides/sessions/session-tokens) · [GitHub Actions 사용량](https://docs.github.com/en/actions/concepts/billing-and-usage) · [GitHub Rulesets 지원 범위](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)

## 운영 의존성 잠금 파일 갱신

`job-serch/mcp_server/requirements.txt`와 `workout-mcp/requirements.txt`는 직접·전이 의존성과 배포 파일 해시를 포함한다. Workout 브라우저 테스트도 별도 잠금 파일을 설치한다. Job Search의 `job-serch/start.sh`와 CI는 동일한 잠금 파일을 사용한다. Python 3.10과 3.11 이상에 서로 다른 버전이 필요한 경우 조건을 적용한다.

```bash
uv --version
uv pip compile --python-version 3.10 --universal --generate-hashes --no-header --no-annotate --no-strip-extras \
  job-serch/mcp_server/requirements.in -o job-serch/mcp_server/requirements.txt
uv pip compile --python-version 3.10 --universal --generate-hashes --no-header --no-annotate --no-strip-extras \
  workout-mcp/requirements.in -o workout-mcp/requirements.txt
uv pip compile --python-version 3.10 --universal --generate-hashes --no-header --no-annotate \
  -c workout-mcp/requirements.txt workout-mcp/requirements-test.in -o workout-mcp/requirements-test.txt
```

생성에는 uv 0.11.21과 공개 PyPI를 사용했다. 특정 패키지를 갱신할 때 해당 컴파일에 `--upgrade-package 패키지명`을 사용한다. 새 환경에서 `pip install --require-hashes`와 `pip check`를 실행한다. 변경된 잠금 파일의 커밋은 PR에서 pip-audit, Job Search 회귀 테스트와 Workout PostgreSQL·브라우저 테스트를 거친다.

## Semgrep 심화 검사

Semgrep 자체 규칙에 공식 Python·JavaScript·OWASP 매핑 규칙 파일 15개를 더했다. `security/semgrep-rules.lock.json`이 원본 커밋과 파일별 SHA-256을 고정한다. 공개 원본에서 규칙만 받아 로컬 검사하고, MCP Apps HTML의 인라인 JavaScript도 추출해 검사한다. 검사기는 로컬 설정, 비활성화된 지표 전송과 버전 확인을 사용한다. 오프라인 설치에는 이미 받은 규칙 파일을 `SEMGREP_RULE_CACHE`로 지정할 수 있으며 해시는 다시 검사한다. 규칙을 검사 산출물로 업로드하지 않는다. [Semgrep 로컬 규칙](https://semgrep.dev/docs/running-rules) · [Semgrep Rules License](https://semgrep.dev/legal/rules-license/)

## 운영 호환성 승인 전 준비

| 대상 | 격리 검증 | 실제 계정·운영 연결에서 확인할 항목 |
|---|---|---|
| Secure MCP Tunnel | `job-serch/start.sh --test`, 합성 stdio와 인증 HTTP 도구 호출 | 별도 스테이징 프로필의 `doctor`와 터널을 확인한다. 일반 채팅에서 목록 갱신 후 읽기 전용 설정 조회를 호출한다. |
| 일반 ChatGPT 웹과 Work | 합성 MCP 호스트에서 원클릭 발송 1회, 실제 MCP SDK의 읽기 전용 도구 응답 | 계정이 테스트 커넥터에 연결됐는지 확인한다. 원클릭 직전에는 새 Run이 없고 버튼 이후 설정 조회와 입력 점검이 순서대로 발생하는지 본다. Work 후속 호출도 확인한다. |
| Notion과 기존 Run 재개 | 합성 UUID, 누락·형식·권한 오류, 기존 v11 Run 재개와 CSV 계약 | 테스트용 Notion 데이터 소스와 격리 Run의 지문을 대조한다. 재개 후 기존 판정이 유지되는지 확인한다. |
| Clerk·운동 앱 | 합성 서명·계정, Chromium 확인 저장, 격리 PostgreSQL에서 A/B 접근 검증 | Clerk 테스트 인스턴스 계정 A/B로 로그인한다. 테스트 DB에서 A가 저장하고 B의 조회·확인 토큰 사용이 차단되는지 확인한다. |
| Neon 권한 | 격리 DB에서 계정별 SQL 경계 | 운영자와 역할 및 필요한 스키마 권한을 검토한다. 실제 운영 레코드 검증 및 쓰기는 별도 사용자 승인 범위에서 진행한다. |

운영 자격증명, 실제 Notion 본문, 개인 문서와 운동 기록은 CI에 전달하지 않는다. 실제 운영 Run, DB 또는 Notion 변경이 필요한 검증은 격리 검증 이후 별도 승인으로 진행한다.
