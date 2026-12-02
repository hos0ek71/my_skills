# 기술 결정과 근거

프로젝트에서 확인한 결정을 기록한다. 새 결정은 적용 대상 SHA, 승인된 작업 명세, 선택 근거, 영향과 검증을 함께 적는다. 병합 전 제안은 별도 상태로 기록한다.

| ID | 상태와 선택 | 확인한 근거 |
|---|---|---|
| DEC-01 | 적용 · 채용공고 분석은 검증 하네스를 사용한다. | 단계별 검사로 수집·판정 누락과 불완전한 CSV를 구분한다. [하네스 계약](../job-serch/harness/README.md) · [PR #3](https://github.com/hos0ek71/my_skiils_private/pull/3) |
| DEC-02 | 적용 · v11 평가는 SQLite 임대와 지문으로 중단된 검토를 이어간다. | 저장된 판정, 기준 범위와 원본 Run을 보존한다. 호스트의 별도 승인과 지원이 확인되면 Work 이벤트를 사용한다. [평가 설계](../job-serch/EVALUATION-V11.md) · [PR #14](https://github.com/hos0ek71/my_skiils_private/pull/14) |
| DEC-03 | 적용 · 단일 런처가 기존 stdio 터널을 관리한다. | 단일 실행, 환경 점검, 안전한 Git 갱신과 키 마스킹을 한 곳에서 처리한다. HTTP/Work 프로필은 서버 문서가 설명한다. [터널 시작 안내](../job-serch/README.md#터널-시작과-업데이트) · [PR #16](https://github.com/hos0ek71/my_skiils_private/pull/16) |
| DEC-04 | 적용 · Workout 브라우저와 MCP는 계정별 PostgreSQL 서비스를 공유한다. | 같은 발급자와 사용자로 같은 owner를 계산한다. 초안 revision과 확인 토큰은 중복 저장 및 버전 충돌을 제어한다. [Workout 설계](../workout-mcp/README.md) · [PR #7](https://github.com/hos0ek71/my_skiils_private/pull/7) |
| DEC-05 | 적용 · Job Pipeline은 증거 단계와 문서 가드를 사용하고, Job Motivation은 채팅용 두 가지 문안을 제공한다. | 파이프라인은 원본의 사실·구조를 보존한 DOCX를 검증한다. 지원동기 플러그인은 공고별로 근거와 출력 상태를 보여 준다. [Pipeline 계약](../plugins/chatgpt-job-pipeline/README.md) · [Motivation 사용법](../plugins/chatgpt-job-motivation/README.md) · [PR #17](https://github.com/hos0ek71/my_skiils_private/pull/17) |
| DEC-06 | 적용 · 기본 PR 검사와 공개 전 이력 심화 검사를 분리한다. | Git Index와 작업 트리를 각각 확인하고 전체 이력·라이선스의 공개 판단을 따로 기록한다. 서비스 의존성은 해시 잠금 파일로 설치한다. [PR #18](https://github.com/hos0ek71/my_skiils_private/pull/18) |
| DEC-07 | 이번 변경 · 루트 `AGENTS.md`와 작업 명세를 두 AI 환경의 진입점으로 사용한다. | 작업 기준 SHA, 승인된 명세와 리뷰 대상 SHA를 맞추면 컨텍스트 차이를 찾을 수 있다. 기존 하위 지침과 모듈 문서는 위임 대상으로 유지한다. [공통 컨텍스트 사용법](../README.md#ai-공통-개발-컨텍스트) · [작업 명세](tasks/shared-agent-context.md) |
| DEC-08 | 제안 · Job Search 런처와 가상환경을 모듈 안으로 완전히 통합한다. | 루트 진입점과 가상환경 fallback을 제거하고 기존 프로필의 절대경로 전환은 운영자에게 맡긴다. [작업 명세](tasks/job-search-layout.md) |

결정의 이유나 변경 시점을 확인할 수 없는 경우 확인할 자료와 미검증 범위를 적는다. 이미 동작하는 코드를 바꾸는 결정은 해당 작업 명세의 영향 범위와 회귀 테스트에 연결한다.
