# LOG-01 · 터널 로그 파일 생성 회귀 수정

- 기준 main: `7a335014b9252ab6c851178210dc035cfb408e87`
- 사용자 승인: 별도 PR #3으로 런처 로그 버그 수정.
- 근거: Mac의 실행 중 tunnel-client가 저장소 루트의 미추적 stdout 파일을 쓰기 모드로 열고 있음(lsof). 기존 런처는 doctor/run에 `--log.file=stdout`을 전달한다. 그 문자열은 실제 파일 경로다.
- 공식 근거: [설정 문서](https://github.com/openai/tunnel-client/blob/master/docs/configuration.md#logging), [플래그와 로그 설정](https://github.com/openai/tunnel-client/blob/master/pkg/runtimeconfig/config.go), [로그 출력 구현](https://github.com/openai/tunnel-client/blob/master/pkg/log/logger.go). 명시적으로 빈 플래그가 환경/프로필 경로보다 우선하고 빈 경로는 stdout을 사용한다. 설치된 운영 바이너리 버전 호환은 별도 확인한다.

## 범위

- 공통 doctor/run 플래그를 `--log.file=`로 수정한다.
- 합성 터널 픽스처가 실제 파일 경로 의미를 모델링하고, 키 마스킹·반복 실행·Git 상태·환경 변수 로그 경로 우선순위 회귀를 검증한다.
- 기존 사용자에게 파일 보존 및 안전한 재시작 절차를 문서화한다.
- INV-01~06, ST-01, SE-01 유지. Git clean 검사 완화, ignore 추가, 자동 로그 삭제, 프로필 변경, 의존성 변경, 서버/하네스 계약 변경, 운영 터널 종료, main 병합 및 공개 전환 제외.

## 완료 기준

| ID | 기준 | 검증 |
|---|---|---|
| AC-1 | doctor/run에 명시적 빈 로그 경로를 전달하고 파일 생성 없이 기존 마스킹 스트림을 사용한다. | 소스 대조 및 합성 터널 회귀 |
| AC-2 | 두 번 실행 후 Git 상태가 깨끗하고 LOG_FILE 환경 경로로도 파일을 만들지 않는다. | 합성 launcher 회귀 |
| AC-3 | 기존 잠금, 인증, 종료, 안전한 Git 갱신, 데이터 보존 유지 | launcher 및 MCP/harness CI, 기본 Security CI |
| AC-4 | 기존 stdout은 운영자가 안전하게 보존한다. 운영 변경 없이 별도 PR 제출. | diff, main SHA 및 README 확인 |

운영 Mac에서의 실제 바이너리 호환 및 재실행/연결 검증은 병합 승인 이후 수행한다. CI 합성 픽스처는 실제 터널 실행의 증거가 아니다.
