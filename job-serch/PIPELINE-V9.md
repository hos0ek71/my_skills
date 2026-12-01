# Job Search MCP v9 연구 및 검증

## 기준과 재현

작업 시작 당시 로컬 `~/job-search-mcp`의 `feat/job-search-mcp`와 GitHub의 `main` HEAD는 모두 `f7452131d6b487014be3c2a28cfbbd0093b5219c`였다. 변경은 `hotfix/job-search-pipeline-v9`에서 진행했다.

실패 Run의 `state.json`과 스테이징 manifest를 읽고 각 입력의 바이트 수와 SHA-256을 대조했다. Downloads 원본, staged batch, 실패 Run의 18개 파일이 모두 일치했다. 기존 `execution.log`는 `page-001.html`에서 Build가 종료 코드 1로 중단됐음을 기록한다. 이 Run의 Notion 범위는 모두 0/0으로 저장돼 있었으므로, 실제 Notion 조회를 끝낸 운영 실행과 구분한다.

| 사이트 및 구조 | 파일 | 실제 페이지 근거 | 일반 카드 | 기준 파서 | v9 |
| --- | ---: | --- | ---: | ---: | ---: |
| 사람인 `default_list_wrap / list_recruiting / list_body` | 14 | 기본 검색 URL과 URL의 `page=2…14` | 658 | 0 | 658 |
| 잡코리아 `tplJobList`의 일반 행 | 4 | 저장 URL은 동일하고 `dvGIPaging .now`는 1…4 | 154 | 151 | 154 |
| 합계 | 18 | 두 검색의 관찰 범위에서 페이지 공백 0 | 812 | 151 | 812 |

사람인 첫 입력 `0.html`은 파일 순서와 달리 실제 6쪽이다. 검색 영역의 일반 카드 50개는 `list_item → box_item`에 있으며 회사명은 `company_nm .str_tit`, 조건은 `recruit_info` 아래에 있다. 기존 파서는 `item_recruit`, `corp_name`, `job_condition`을 탐색한다. 같은 `list_item` 클래스인 광고와 보조 패널은 검색 결과의 일반 카드 경로 밖에 있다. 잡코리아 마지막 페이지에서 빠진 3건은 `/Recruit/GI_Read/<id>/Ext` 상세 경로를 썼다. 정상 행과 같은 검색 결과 표에 있었고 광고 `AgiList` 밖이었다.

사람인 기본 검색 URL의 필터와 정렬 기본값이 뒤쪽 URL과 일치했고 각 페이지의 공고 ID를 대조했다. 잡코리아는 저장 URL보다 DOM의 현재 페이지를 우선했다. 두 사이트에서 추출한 사이트별 공고 ID 중복은 0건이었다. 숫자가 없는 파일명과 저장 순서는 누락 판정에 사용하지 않았다. 이 결과는 저장된 두 검색의 관찰 범위에 해당한다. 모든 신규 검색의 시작과 끝 페이지를 자동 증명하는 기능은 별도 과제다.

원본 파일명, 전체 저장 URL, SHA-256, 기준·개선 파서의 파일별 추출 및 실패 수, 필드 누락, 중복과 오류는 Mac의 `~/.job-search-mcp/v9-local-verification/reproduction.json`에 보존했다. 원본 HTML, URL 쿼리, Notion 행은 Git 추적에서 제외했다.

## 실행 구조와 병목

```mermaid
flowchart LR
    Mac["Mac 전용 폴더"] --> Run["MCP 스냅샷 및 작업 큐"]
    Chat["ChatGPT 어댑터"] --> Run
    Notion["Notion 지원 이력·기준·프로젝트"] --> Chat
    Run --> Build["Build: 파일별 추출·중복 제거·지원 회사 제외"]
    Build --> Collect["Collect: 본문과 수집 상태"]
    Collect --> Pack["Pack: 검토 배치"]
    Pack --> Chat
    Chat --> Judge["판정 규칙 검증"]
    Judge --> CSV["Outputs: 순위·근거 CSV"]
```

- **입력과 실행**. `server.py`가 MCP 명세와 오류 응답을 관리하고 `runner.py`가 한 작업씩 하네스를 실행한다. v8은 운영자 터미널에서 staging 실행 및 Batch ID 복사가 필요했다. v9는 `inspect_input_folder`와 `begin_inbox_pipeline`으로 같은 기능을 수행하고 이미 올린 입력이나 진행 중인 Run을 찾는다. 운영자가 Mac과 인증된 터널을 켜 둔 동안에는 매번 터미널과 ID가 필요 없다.
- **Notion과 판정**. 목록을 시작하기 전 ChatGPT가 스키마와 저장 뷰를 확인하고 권한 내에서 지원 회사·기준·경험을 읽는다. Python에는 지원 이름과 조회 건수만 전달한다. Python은 조회 건수의 일관성을 확인하고, ChatGPT는 실제 읽은 출처와 공고 데이터를 대조한다. 규모가 큰 경우 묶음별 판정을 계속 제출할 수 있다. 빈 목록에는 판정 호출을 생략한다.
- **검증과 복구**. Build → Collect → Pack → Outputs는 각 명령의 종료 코드와 산출물 검증이 필요하다. 이전 파일, 검증된 단계와 새 Run의 관계를 해시로 기록한다. 불완전한 입력·확인 실패·미판독 본문을 결과 상태에 반영한다. `input-report.json`은 원본별 보고서이며 상태 응답이 원본 파일명을 다시 연결한다.
- **비용**. v8 로컬 방식에서도 MCP 시작 후에는 같은 큐를 사용했다. v9는 입력 확인 1회와 시작 1회에 고정하고, 이후 호출 수는 실제 Collect 시간과 검토 분량에 따른다. 실제 파일에서 파싱보다 사이트별 요청 간격, 상세/회사 페이지 조회, 검토 페이지·판정 전송이 병목이다. 같은 호스트의 기존 2초 간격을 유지하고 Collect 단계의 전체 제한을 30분에서 3시간으로 늘렸다. 장시간 작업은 다음 채팅에서 동일 Run을 이어갈 수 있다.
- **원본 코드의 두 배포 경로**. `job-serch/`가 기준이다. 스킬-only 패키지도 로컬 실행용 스냅샷을 포함하므로, GitHub Actions가 두 사본의 실행 스크립트가 같은지 비교한다. MCP 전송은 stdio 또는 로컬 HTTP와 기존 터널을 사용한다. 이 구조 자체는 클라우드에서 사용자 파일 시스템을 읽는 권한을 만들지 않는다. [MCP 전송 명세](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) · [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

## 파서 선택

동일한 원본 18개를 Mac에서 프로세스별로 한 번씩 읽고 경과 시간과 프로세스 최대 RSS를 측정했다. 표준 파서는 실제 필드·ID 추출까지 수행했다. 대안은 동일한 범위와 카드 후보 812건을 찾도록 최소 XPath/CSS만 적용했으므로 대안의 값은 전체 추출 속도나 정확도와 동치가 아니다.

| 구현 | 경과 시간 | 최대 RSS | 평가 |
| --- | ---: | ---: | --- |
| 현재 `HTMLParser` 트리와 사이트 어댑터 | 1.05초 | 73.94 MiB | 추가 런타임 의존성 없이 전체 필드 검증 |
| lxml HTMLParser + XPath | 0.39초 | 95.06 MiB | 탐색은 가장 빠름. 네이티브 의존성과 깨진 HTML 복구 결과 차이를 검증해야 함 |
| Beautiful Soup + lxml/CSS | 2.04초 | 143.48 MiB | CSS 가독성이 좋으나 추가 트리 비용 |
| Beautiful Soup + html.parser/CSS | 2.55초 | 130.44 MiB | 내장 파서 사용, 별도 트리 및 CSS 의존성 |

표준 라이브러리 트리를 유지했다. 사이트별 함수와 구조 시그니처를 두고, 검증된 목록의 카드 범위만 추출한다. 정적 JSON-LD는 기존 호환 경로로 유지하고 JavaScript 및 임의 hydration 스크립트는 실행하지 않는다. CSS/XPath와 Scrapy의 파서 분리 패턴은 사이트가 늘거나 DOM 복구가 실제 장애가 될 때 검토한다. AI는 새 마크업의 분석과 fixture 제안에 활용할 수 있다. 공고 식별자나 필수 필드가 확인되지 않은 결과는 목록에 포함하지 않는다. [Python HTMLParser](https://docs.python.org/3/library/html.parser.html) · [lxml 파싱 옵션](https://lxml.de/parsing.html) · [Beautiful Soup 파서 비교](https://www.crummy.com/software/BeautifulSoup/bs4/doc/index.html) · [Scrapy selectors](https://docs.scrapy.org/en/latest/topics/selectors.html)

## 보안과 데이터 범위

| 경로 | 적용한 검사 | 남은 경계 |
| --- | --- | --- |
| 전용 폴더 및 staged 파일 | 사용자 소유·비공개 디렉터리, dirfd 상대 접근, 최종 심볼릭 링크 차단, 파일 소유권·하드링크·크기·변경 검사, SHA-256 | 운영자가 지정한 폴더 상위 경로와 동일 계정 파일 권한은 OS의 신뢰 경계 |
| MCP 첨부 | 정확한 호스트 정책, HTTPS, 공개 IP, DNS pinning, 원래 TLS 이름 검증, redirect 금지 | 실제 ChatGPT 첨부 활성화와 호스트 호환성은 배포 후 확인 |
| 상세·홈페이지 수집 | HTTPS, 모든 DNS 응답의 공개 IP 확인, pinning, TLS 검증, 동일 호스트 최대 3회 redirect, 응답 크기 제한과 호스트별 속도 제한 | HTTP 전용·교차 호스트 이동은 수집 실패로 표시. 원 사이트 접근 제한 유지 |
| 로그·본문 | URL·자격증명 마스킹, Build의 지원 회사 필터 집계만 로그로 전달, 본문에서 검토 배치 제어 행 분리 | 텍스트는 비신뢰 입력. ChatGPT 스킬 경계는 호스트 차원의 도구 샌드박스와 별개 |
| CSV·상태 | 수식 접두사 이스케이프, row_id·공고 ID·근거·출처 연결, 결과 SHA-256, 단일 데이터 디렉터리 실행 잠금 | 운영자가 저장된 Run을 관리. 앱의 권한과 비밀 관리가 필요 |

## 적용 우선순위와 확인 결과

| 우선순위 | 반영 |
| --- | --- |
| P0 | 원본 재현, 사람인 두 구조 및 잡코리아 `/Ext` 지원, 필드·페이지·중복 검사, 일부 입력 실패 격리 |
| P0 | 최초 설정 후 전용 폴더 자동 탐색, 상태와 스냅샷 해시, 기존 첨부·staged 계약 유지 |
| P1 | Collect/Pack 제한 복구, 변경 버전 연결 Run, Notion 범위, 묶음 판정, 출력 검증, 상세 수집 HTTPS 보호 |
| P1 | 오프라인 테스트와 CI 명세, 문서 및 스킬 갱신 |
| P2 | ChatGPT 새 연결에서 실제 도구 목록, 장시간 호출 복귀, 클라이언트 CSV 전달과 전량 라이브 평가 확인 |

- 이 작업에서 실제 Notion 지원 목록 45/45, 기준 범위 15/15, 프로젝트 4/4를 확보했다. 지원 회사 40건을 제외하고 772건을 수집 대상으로 확인했다.
- 원본 18개와 실제 지원 회사 배열을 사용해 Build, Collect, Pack, Outputs를 검증했다. 수집 네트워크만 오프라인 응답으로 대체해 772건이 `partial`로 남고, 순위권이 0건이며, 두 CSV의 행·근거·해시가 일치함을 확인했다.
- 실제 요청에서 사람인과 잡코리아 일반/Ext을 따로 시험했다. 3건 중 2건은 텍스트+이미지가 수집됐고 1건은 본문이 비어 있었다. 전량 실운영 수집·판정의 완료 근거는 별도로 필요하다.
- 기존 ChatGPT 연결은 `Session terminated`를 반환했다. Mac 터널 진단에서도 기존 프로필이 참조하는 런타임 키 환경변수가 설정돼 있지 않았다. 저장소 변경과 기존 앱의 설치/갱신은 별개다. [OpenAI 도구 갱신 절차](https://developers.openai.com/plugins/deploy/connect-chatgpt)
- 현재 파일 복구 단위는 새 HTML 스냅샷 또는 전체 스냅샷을 재생하는 연결 Run이다. 이전 부분 결과에 보정 파일만 병합해 순위를 재계산하는 기능과 ChatGPT 네이티브 CSV 업로드는 후속 범위다.

### CI 및 추가 운영 확인

- Mac에서 MCP, 하네스, 추출, 순위 검증, CSV 비교, 잡플래닛 테스트 총 107개가 통과했다. GitHub Actions에서 PR의 MCP 도구 계약, 패키지 동기화와 하네스 검사도 통과했다. [PR 검사](https://github.com/hos0ek71/my_skiils_private/pull/11/checks)
- 전체 파일로 시작한 검증 전용 라이브 Collect는 163건에서 종료해 중간 파일을 보존했다. 수집 상태는 혼합 55건, 텍스트 45건, 이미지 40건, 본문 없음 22건, 요청 실패 1건이었다. 이 작업으로 전량 평가 또는 채팅 파일 전달을 확인하지는 않았다.

### PR #11 리뷰 반영

- 자동 실행의 기본 범위는 현재 전용 폴더 전체다. 완료된 1~5쪽 중 3쪽만 바뀌어도 새 Run의 입력에는 1~5쪽 전체가 들어간다. 명시적으로 요청한 증분 분석은 완료 Run의 SHA-256만 제외한다. 폴더를 읽는 동안 먼저 읽은 파일이 바뀌면 스캔을 다시 요청한다.
- Notion 세 소스를 다시 조회했다. 지원 회사 45건, 사용자 컨텍스트 전체 26건, 프로젝트 4건이며 모두 마지막 페이지까지 확인했다. 평가 기준 15건의 구성은 기본 프로필 4건, 학력·교육 3건, 희망 근무환경 4건, 취업 기준 영역 3건, 확인 필요 1건이다. 컨텍스트 전체에는 경력·프로젝트 4건, 관심사 4건, AI 응답 선호 3건도 있다. 앞으로 두 범위를 별도 항목으로 남긴다.
- 대규모 상세 수집과 이미지 전용 본문 판독은 운영 검증 항목으로 유지한다. 목록만으로 명확한 제외를 적용하려면 먼저 사용자 기준과 목록 필드가 일치하는 사례를 확인하고, 근거가 모자란 행은 상세 수집 대상에 남겨야 한다. 20개 Run 한도와 수동 보관은 현재 운영 범위다.
- 보존한 실제 HTML 18개를 다시 실행해 SHA-256 일치와 사람인 658건, 잡코리아 154건을 재확인했다.
- 실제 공고 3건에서 저장한 구조화 입력으로 Mac의 전용 폴더 → MCP stdio → 실제 상세 수집 → Notion 근거 판정 → CSV를 실행했다. 수집 상태는 텍스트 1건, 혼합 1건, 이미지 전용 1건이었다. 이미지 전용은 미판독으로 표시해 최종 상태는 `partial`이었다. MCP 클라이언트가 순위 3행, 근거 39행의 연결 및 CSV 두 개와 manifest의 다운로드 바이트·SHA-256을 확인했다.
- 리뷰 반영 후 Mac 관련 테스트 112개가 통과했다. 기존 ChatGPT MCP 연결은 여전히 세션 종료를 반환했고, 터널 진단은 키 환경변수가 없다고 보고했다.
