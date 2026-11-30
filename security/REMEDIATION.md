# 운영 설정 이전과 검사

1. 운영 저장소와 기존 Run, HTML, CSV, SQLite, Notion 및 운동 기록 원본을 현재 비공개 위치에 유지한다. 로컬 이력서 원본은 Git이 추적하지 않는 접근 제한 폴더에 보관한다.
2. `config/example.json`을 `~/.config/my-skiils/config.json`에 복사한 뒤 소유자는 자신으로, 권한은 `0600`으로 설정한다. 기존 Notion 지원 이력, 취업 기준과 프로젝트 데이터 소스의 하이픈 포함 UUID를 각 항목에 넣는다. 런처가 다른 위치를 사용해야 할 때는 `JOB_SEARCH_CONFIG_FILE`을 설정한다. 사용자 전용 환경에서 `JOB_SEARCH_NOTION_SOURCES`로 세 UUID의 JSON 객체를 지정할 수도 있다.
3. 이력서 플러그인에는 동일 설정의 `application_paths`를 개인 경로 대응표로 제공한다. 문서 작업 시 `JOB_APPLICATION_DOCUMENT_ROOT`를 승인된 작업 디렉터리로 지정하고, 원본과 출력 작업 폴더를 그 안에 배치한다. Jobstack 원본을 기존에 신뢰하고 설치한 경우 `JOBSTACK_HOME`으로 연결한다.
4. Secure MCP Tunnel은 `start.sh`의 기존 직렬화된 stdio 프로필로 연결한다. 기존 Keychain 키를 사용한다. `--http`를 사용하는 별도 운영자만 네 가지 OAuth 설정 또는 격리 환경의 개발 토큰을 제공한다.
5. 운동 앱의 공개 자원 URL·issuer·DB 설정은 배포 비밀 설정에 둔다. 표준 Clerk 브라우저 세션에는 별도 audience를 설정할 필요가 없다. 커스텀 브라우저 세션 audience가 필요하면 `WORKOUT_CLERK_SESSION_AUDIENCE`를 MCP 리소스 audience와 다른 문자열로 지정한다. 브라우저가 로그인 세션을 받아 `sid`·`azp`가 포함된 Bearer 요청을 보내는지 스테이징에서 확인한다. `Origin`이 생략되는 일부 Clerk 흐름은 이 특정 웹 API 기준에 맞지 않을 수 있다.

## 검사 실행

Python 3.12 가상환경에서 `security/requirements.txt`와 두 서비스와 문서 플러그인의 requirements를 설치한다. Node.js와 Gitleaks 8.30.1을 PATH에 둔다. 전체 모드는 TruffleHog 3.100.1 및 별도 환경의 Semgrep 1.187.0과 Cisco MCP Scanner 4.8.7을 추가한다. Gitleaks는 검사 대상을 추적 파일의 현재 작업 트리로 제한한다. 새 파일은 Git에 스테이징한 뒤 검사가 적용된다.

```bash
./scripts/security-check.sh
./scripts/security-check.sh --quick
./scripts/security-check.sh --full
./scripts/security-check.sh --history
./scripts/security-check.sh --help
```

`PASS`는 실행한 검사의 통과, `FAIL`은 탐지 또는 실행 이상, `SKIPPED`는 모드에 따라 생략, `UNAVAILABLE`은 도구 또는 완전한 이력 범위의 부재를 뜻한다. `FALSE POSITIVE`는 검토한 합성 입력을 표시하며 검사 종료 코드는 유지한다. 종료 코드 0, 1, 2는 각각 선택한 검사 통과, 실패, 검사 불가를 뜻한다. 로컬 전체 이력 검사 전에 원격 브랜치, 태그, PR head를 가져오고 shallow 상태를 확인한다. TruffleHog는 별도 bare 사본의 참조를 검사하며 Gitleaks는 로컬 reflog도 검사한다. 스캔 결과 원문을 CI에 업로드하지 않는다.

GitHub 필수 체크 후보는 `Security checks`, `Workout with isolated PostgreSQL` 및 기존 기능 테스트다. PR과 Push에서 운영 Secret을 참조하지 않는다. 오탐 정리는 검사 도구·규칙·파일·근거·승인자·만료일과 함께 추적한다. 범용 규칙을 끄는 예외는 두지 않는다.

[Clerk 세션 토큰](https://clerk.com/docs/guides/sessions/session-tokens) · [GitHub Actions 사용량](https://docs.github.com/en/actions/concepts/billing-and-usage) · [GitHub Rulesets 지원 범위](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)
