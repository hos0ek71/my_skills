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
