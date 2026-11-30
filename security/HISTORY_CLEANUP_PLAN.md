# Git 이력 정리 선택지

| 방식 | 장점 | 공개 전 작업과 잔여 위험 |
|---|---|---|
| 기존 저장소 공개 | 기존 URL과 버전 흐름을 유지 | 전체 브랜치와 태그, PR 참조와 GitHub 캐시, 작성자 메타데이터, Actions 로그와 Artifacts까지 정리해야 한다. 커밋·태그 ID와 서명이 바뀌며 타인의 복제본을 통제할 수 없다. |
| 별도 공개 저장소 | 비공개 운영 저장소, PR 및 운영 데이터를 보존하고 검증한 파일로 새 이력을 시작할 수 있음 | 공개 대상의 출처와 라이선스 검토 및 기능 조립이 필요하다. 원본 PR과 Git 이력은 비공개에 남는다. |

**권장 방식은 별도 공개 저장소다.** 새 작업 디렉터리에서 공개 승인 받은 소스와 예시 설정만 복사한다. 미확인 외부 스킬 또는 gitlink, 개인 설정, 채용 자료, 사용자별 기록, 과거 Git 객체를 제외한다. 공개 가능한 작성자 메타데이터로 첫 커밋을 만들고 새로운 전체 이력, 설치 패키지 및 소스를 검사한다. 저장소 생성과 공개 설정은 사용자 결정 후 적용한다.

기존 저장소를 공개하기로 선택한 경우 승인 이후에 다음 순서를 따른다.

1. 기존 refs와 운영 데이터를 접근 제한된 위치에 백업한다. 유효한 인증정보가 확인되면 해당 서비스에서 폐기와 재발급을 먼저 승인받는다.
2. 별도 로컬 mirror에서 최신 브랜치, 태그, PR head와 커밋 메타데이터 목록을 확정한다. 민감 파일의 이전 이름까지 수집하고, 원문을 콘솔에 표시하지 않는 비공개 경로·문자열·메일맵 파일을 만든다.
3. 새 사본에서 `git-filter-repo --sensitive-data-removal`과 승인된 제거 목록을 사용해 실험한다. 기존 클론의 객체, 서명, PR 차이와 달라진 커밋 ID를 검토한다. 두 비밀정보 스캐너 및 개인정보·라이선스 검사를 재실행한다.
4. 원격 갱신 필요 범위를 사용자에게 승인받는다. GitHub PR 참조와 캐시의 처리 가능 여부를 지원팀에 확인한다. 영향받는 클론 및 포크의 소유자에게 재복제 또는 별도 정리를 요청한다.
5. GitHub 로그, 접근 가능한 Artifacts, PR 대화와 Releases를 다시 확인한 후 최종 공개 여부를 다시 결정한다.

[GitHub의 민감정보 이력 제거 안내](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) · [공개 전환의 영향](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)
