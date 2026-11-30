# 검사 도구 선정

비용은 설치와 실행 부담이다. 아래 OSS CLI를 직접 사용할 때 유료 서비스 가입은 필요 없다. 원격 서비스와 DB 갱신의 범위를 구분한다.

| 도구 · 공식 문서 | 라이선스 | 검사 범위와 외부 접근 | 비용 및 적용 |
|---|---|---|---|
| [Gitleaks](https://github.com/gitleaks/gitleaks) | MIT | 파일, 압축물, Git 패치의 비밀정보 패턴. 로컬 실행 | 낮음. 기본, 8.30.1 |
| [TruffleHog](https://github.com/trufflesecurity/trufflehog) | AGPL-3.0 | Git·파일 자격증명 탐지. 확인 및 업데이트를 명시적으로 끔 | 중간. 전체 이력 교차 검사, 3.100.1 |
| [Semgrep CE](https://github.com/semgrep/semgrep) | LGPL-2.1 | 다중 언어 패턴. 로컬 규칙, 버전 체크와 지표 전송 끔. 상용 분석 별도 | 중간. 심화 선택, 1.187.0 |
| [Bandit](https://github.com/PyCQA/bandit) | Apache-2.0 | Python AST. 로컬 실행 | 낮음. 기본, 1.9.4 |
| [pip-audit](https://github.com/pypa/pip-audit) | Apache-2.0 | Python 해결 버전, 알려진 취약점과 SBOM. 패키지·버전 조회에 공개 PyPI 또는 OSV 사용 | 낮음~중간. 기본, 2.10.1 |
| [zizmor](https://github.com/zizmorcore/zizmor) | MIT | Actions 워크플로와 액션 참조 보안. 기본은 `--offline` | 낮음. 기본, 1.33.1 |
| [Cisco MCP Scanner](https://github.com/cisco-ai-defense/mcp-scanner) | Apache-2.0 | MCP 도구·프롬프트·리소스. YARA는 오프라인, LLM 및 API 옵션에는 별도 서비스 구성 필요 | 중간~높음. 격리 환경에서 선택 검사, 4.8.7 |
| [Trivy](https://github.com/aquasecurity/trivy) | Apache-2.0 | 파일시스템, 컨테이너, IaC, 취약점, SBOM. 공개 DB 갱신 | 중간~높음. 배포 이미지가 생길 때 선택 |
| [OSV-Scanner](https://github.com/google/osv-scanner) | Apache-2.0 | 다중 생태계 잠금 파일과 SBOM. 공개 OSV DB 또는 사전 다운로드 | 중간. 현재 Python 범위는 pip-audit와 중복 |
| [ShellCheck](https://github.com/koalaman/shellcheck) | GPL-3.0 | Bash 및 셸 스크립트. 로컬 실행 | 낮음. 기본, 0.11.0 |
| [git-filter-repo](https://github.com/newren/git-filter-repo) | GPL-2.0 또는 MIT | Git 이력 정리. 로컬 실행 | 낮음. 승인된 정리 작업 전용 |

기본 MCP 검사는 표준 입출력 도구와 인증 경계, 웹 세션 및 런처 메시지 회귀 테스트로 구성한다. 외부 도구 설명을 모델 API에 보내는 검사는 활성화하지 않는다. 도구가 요구하는 실행 리소스와 의존성 충돌로 Semgrep과 Cisco MCP Scanner의 가상환경을 나누었다.
