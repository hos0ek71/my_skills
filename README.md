# My Skills

채용공고 탐색과 지원서 작성, 운동 기록에 쓰는 개인 AI 에이전트 스킬과 앱을 모아둔 저장소입니다. 프로젝트별 사용법과 설정은 아래 README에서 확인할 수 있습니다.

## 프로젝트

| 프로젝트 | 주요 기능 | 상세 문서 |
| --- | --- | --- |
| 채용공고 검색 | 저장한 채용공고 HTML을 분석하고, Notion 지원 이력을 반영해 지원순위와 평가근거를 CSV로 생성합니다. | [`job-serch` README](job-serch/README.md) |
| 지원서 작성 스킬 | 공고와 경험 근거를 바탕으로 회사별 자기소개서를 쓰고 이력서 등 지원서류를 검토합니다. | [`resume-forme` README](resume-forme/README.md) |
| 운동 기록 앱 | ChatGPT와 웹에서 운동 루틴을 선택하고, 지난 기록을 바탕으로 오늘의 목표를 제안받아 운동을 기록합니다. | [`workout-mcp` README](workout-mcp/README.md) |
| 운동 기록 모바일 앱 | Flutter에서 합성 운동 기록, 기구별 분석, 루틴 편집·점검을 실행합니다. | [`workout-mobile` README](workout-mobile/README.md) |

## ChatGPT 플러그인

| 플러그인 | 주요 기능 | 상세 문서 |
| --- | --- | --- |
| Job Search | ChatGPT에서 Job Search MCP의 채용공고 분석을 시작하고 진행 상황을 확인합니다. | [Job Search README](plugins/chatgpt-job-search/README.md) |
| Job Pipeline | 공고 조사부터 근거 검토까지 진행해 이력서와 자기소개서를 각각 DOCX로 만듭니다. | [Job Pipeline README](plugins/chatgpt-job-pipeline/README.md) |
| 회사별 지원동기 | 공고 또는 모집 포스터와 Notion 경험을 대조해 자기소개서용·이력서용 지원동기를 채팅에 작성합니다. | [회사별 지원동기 README](plugins/chatgpt-job-motivation/README.md) |

## AI 공통 개발 컨텍스트

- 개발과 리뷰를 시작할 때 [저장소 지침](AGENTS.md), [요구사항](docs/REQUIREMENTS.md), [시스템 구조](docs/ARCHITECTURE.md), [기술 결정](docs/DECISIONS.md), [리뷰 정책](docs/REVIEW_POLICY.md)을 확인합니다.
- 새 작업의 테스트 설계와 누적 회귀는 [테스트 정책](docs/TEST_POLICY.md) 및 [Development Harness 초기 구성](dev-harness/README.md)을 따릅니다. 자동 검증기는 별도 구현 단계입니다.
- Codex와 ChatGPT 웹에서 같은 기준 커밋과 작업 명세를 사용합니다. [작업 명세 양식](docs/tasks/TEMPLATE.md) · [웹 리뷰 요청 예시](docs/REVIEW_POLICY.md#chatgpt-웹에서-리뷰-시작) · [보안 검사 가이드](security/REMEDIATION.md)
- 프로젝트 README를 작성하거나 정리할 때 공통 목차와 작성 기준을 따릅니다. [프로젝트 README 템플릿](docs/README_TEMPLATE.md)
