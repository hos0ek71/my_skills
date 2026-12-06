# Development Harness — 설계 및 검증 계약

상태: 초기 구성 / 실행기 미구현. 이 디렉터리는 제품 런타임이 아니다.

- [공통 테스트 정책](../docs/TEST_POLICY.md): 사용자와 ChatGPT가 설계·테스트 계약을 확정하고 Orca가 구현하는 G1~G4.
- [DH-01 작업 명세](../docs/tasks/dev-harness-foundation.md): CLI/검증기/CI 후보, 범위와 실패 테스트.
- [manifest 스키마](templates/task.tests.schema.json): 기계 판독 형식의 초안.
- [합성 예시](templates/task.tests.example.json): 형식 설명용. EXAMPLE-01, 0 SHA, 존재하지 않는 예시 명세 경로는 의도된 예시 값이며 실제 승인이나 실행 대상으로 사용하지 않는다.

향후 각 기능의 실제 manifest는 `docs/tasks/<task>.tests.json`에 둔다. 본문 Markdown과 함께 고정한 spec SHA에 연결한다. 테스트 코드 자체는 모듈의 기존 테스트 폴더에 축적한다. 과거 기능의 RED를 반복할 필요는 없지만 누적 GREEN/회귀는 계속 확인한다.

이 단계에서는 아래 예정 명령이 존재하지 않는다: `validate-spec`, `verify-red`, `verify-green`, `verify-review`. 실행기·독립 CI·필수 병합 체크를 도입하기 전에는 수동 개발 지침이며, JSON 스키마만으로 테스트 품질이나 승인 사실·실행 성공을 보장하지 않는다.
