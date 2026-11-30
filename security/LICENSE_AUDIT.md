# 라이선스와 재배포 점검

| 자산 | 확인 내용 | 공개 전 조건 |
|---|---|---|
| 저장소 작성 코드 | 루트에 명시적 라이선스 파일이 없다. | 작성자가 권리를 확인하고 라이선스를 직접 선택한다. |
| `resume-forme/jobstack` 및 관련 스킬 | Git 인덱스에 gitlink가 있고 현재 `.gitmodules` 매핑을 찾지 못했다. 일부 프리앰블과 레퍼런스가 jobstack 소스를 직접 참조한다. | 원본 URL, 고정 커밋, 저작권자 및 재배포 범위를 확인한다. 미확인 파일은 공개 대상에서 제외한다. |
| 채용 플러그인 배포 ZIP | 현재 ZIP의 8개 엔트리, 풀린 크기 47,422바이트를 확인했고 소스에서 재생성하는 CI 계약이 있다. | 원본 스킬과 참조 문서가 공개 가능한지 확인한 뒤 ZIP을 생성한다. |
| Python | `pip-licenses`로 격리 환경을 검사했다. MIT, Apache-2.0, BSD, PSF 계열 외 MPL-2.0 및 LGPL-3.0-only 메타데이터를 관찰했다. | 소스 배포와 바이너리 재배포를 구분한다. 산출물에 라이브러리를 번들링하려면 해당 배포물의 라이선스 전문과 제공 의무를 검토한다. |
| JavaScript | 공개 npm 메타데이터에서 `@clerk/clerk-js@6.48.1`과 `@clerk/ui@1.46.0`의 MIT 선언을 확인했다. 브라우저는 Clerk 설정의 CDN에서 로드한다. | 자체 미러링이나 번들링 시 npm 라이선스 전문 및 전이 청크의 의무를 검토한다. |
| 운동 앱 아이콘과 문서·이미지 | 추적 파일에 PNG 자산이 있으며 저작권 확인 자료는 저장소에 없다. | 생성 경로와 재배포 권한을 확인한다. |

SBOM은 배포 Python 의존성을 별도 가상환경에 해결한 뒤 `pip-audit -f cyclonedx-json`으로 생성할 수 있다. 외부 CDN과 gitlink, 이미지의 권리 판단은 별도 목록으로 관리한다. 의존성을 참조하는 것과 해당 코드·바이너리를 재배포하는 것은 의무가 다를 수 있다.

직접 작성한 구성 요소에는 유지보수와 특허 허여를 명시하고 싶다면 Apache-2.0을, 간결한 허용 라이선스를 원하면 MIT를 검토할 수 있다. 외부 코드의 기존 라이선스와 표시 의무는 각각 유지한다.

[GitHub 라이선스 안내](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) · [Clerk JavaScript SDK](https://github.com/clerk/javascript)
