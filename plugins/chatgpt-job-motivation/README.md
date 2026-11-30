# 회사별 지원동기 · ChatGPT 웹

공고 URL을 보내면 채용 법인·직무와 회사의 사업·인재상을 조사하고, 연결된 Notion에서 맞는 프로젝트 경험을 찾아 **공고·직무별로 자기소개서용 지원동기와 이력서용 2~3문장**을 같은 채팅 표에 작성한다. 같은 회사의 공고라도 ID나 직무가 다르면 각각 받는다. 원래 job_pipeline의 [지원동기 작성 가이드](skills/job-motivation/references/motivation-guide.md)를 신규 작성과 기존 문안 수정에 사용한다.

## 처음 한 번

1. [설치용 ZIP](../chatgpt-job-motivation.zip)을 내려받는다. 웹에서 업로드 권한이 있는 계정으로 **Admin Console → Plugins → Add → Upload plugin**을 열고 ZIP을 올린다. ChatGPT의 Plugins에서 **회사별 지원동기**를 설치한다. 메뉴 제공 여부는 워크스페이스 권한에 따른다. [플러그인 설치 안내](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt)
2. **Settings → Plugins → Notion**에서 경력·프로젝트 페이지를 읽을 수 있는 계정을 연결한다. 이미 연결했다면 같은 채팅에서 해당 페이지를 열 수 있는지 확인한다. ‘프로젝트·경험 증빙’처럼 알아볼 수 있는 이름이 있으면 검색할 수 있다. 동명 페이지가 있으면 첫 대화에서 원하는 페이지 링크를 알려 준다. 반복해서 쓸 경우 비공개 ChatGPT 프로젝트의 지침에 두 페이지 링크를 넣어 둬도 된다. [Notion 연결 안내](https://help.openai.com/en/articles/12532955-notion-app-and-setup-in-chatgpt)
3. 웹 검색과 이미지 열람이 가능한 채팅에서 `@`를 입력하고 **회사별 지원동기**를 선택한다. 필요하면 같은 대화에서 Notion도 선택한다.

GitHub에서 버전을 관리하는 워크스페이스는 ZIP 업로드 대신 **Admin Console → Plugins → Add → Import marketplace**를 사용할 수 있다. Source는 `https://github.com/hos0ek71/my_skiils`, Path는 `plugins`, Branch는 `main`이다. 가져오기 결과에서 **회사별 지원동기**를 확인한 뒤 설치한다. 비공개 저장소라면 가져오는 GitHub 계정에 읽기 권한이 필요하다. [GitHub 가져오기 안내](https://help.openai.com/en/articles/20001504-importing-and-syncing-plugin-marketplaces-from-github)

## 사용할 때

> @회사별 지원동기 [채용공고 URL]

공고 URL을 한 줄에 하나씩 보낸다. 자기소개서 문항이나 글자 수 제한이 있으면 같이 적는다. 기존 문안을 수정할 때는 원문과 바꿀 범위를 함께 보낸다. 첫 실행에서 Notion 경로가 불명확하면 다음처럼 지정할 수 있다.

> 내 경험은 연결된 Notion의 [경력 페이지 링크]와 [프로젝트 페이지 링크]에서 확인해 줘. 이 공고는 자기소개서 지원동기를 500자 이내로 써 줘. [채용공고 URL]

| 공고를 읽은 결과 | 채팅에서 받는 내용 |
| --- | --- |
| 사업·직무·본인 경험의 접점이 확인됨 | 회사 요약, 자기소개서·이력서용 문안 두 행, 공고·회사·경험 출처 |
| 공식 인재상이 확인되지 않음 | 공식 인재상 확인 결과와 해당 공고에서 직접 읽은 업무상 기대를 구분한 묶음 |
| 포스터의 직무 행이나 자격요건이 흐림 | 원본 이미지·동일 공고의 공식 게시본을 확인한 뒤에도 필요한 경우 해당 구간 캡처 요청 |
| Notion 열람 또는 본인 기여 확인이 필요함 | 이미 확인한 회사·공고 근거와 이어 쓰는 데 필요한 경험 항목 |

웹 검색·이미지 열람·Notion 조회는 해당 ChatGPT 대화에 제공된 도구를 사용한다. 긴 포스터를 첨부하면 코드를 쓸 수 있는 환경에서는 원래 폭의 이미지로 나눠 읽을 수 있다. 한 회사에서 자료가 더 필요해도 다른 회사의 완성본은 같은 응답에서 확인할 수 있다.

응답 끝에는 공고·사업·경험의 검증 상태와 입력·중복·완료·보류·실패 건수가 표시된다. 공통 Notion 자료는 한 번 읽고 실제 열람한 행·페이지와 개인 기여의 제한을 기록한다. 공고마다 같은 행을 다시 인용해도 조회 수는 그대로다.

## 패키지 검증과 재생성

저장소 루트에서 실행한다. Pillow는 이미지 테스트, python-docx는 기존 Job Pipeline 회귀 테스트에 사용한다. 원본 가이드가 바뀌면 아래 `cp`로 배포용 사본을 동기화한다.

```bash
cp resume-forme/job_pipeline/references/motivation-guide.md plugins/chatgpt-job-motivation/skills/job-motivation/references/motivation-guide.md
python3 plugins/package_job_motivation.py
python3 -m unittest discover -s plugins/tests -v
python3 -m unittest discover -s plugins/chatgpt-job-pipeline/skills/job-pipeline/tests -v
```

[Job Motivation CI](../../.github/workflows/job-motivation.yml)는 두 테스트 모음을 실행하고, 가이드 사본과 원본, 다시 만든 ZIP과 배포 ZIP을 바이트 단위로 대조한다.

## 실제 웹 환경에서 확인할 항목

오프라인 테스트는 묶음 집계·검증 규칙, 이미지 처리, 패키지 내용과 기존 플러그인 회귀를 확인한다. 실제 계정의 웹 설치와 연결된 Notion에 대해서는 다음 항목을 별도로 확인해야 한다.

1. 일반 ChatGPT 웹에서 ZIP 설치 후 새 대화의 `@` 목록에 플러그인이 나타나는지 확인한다.
2. 연결된 Notion 경력 DB에서 접근이 허용된 행 하나를 지정하고, 응답에 표시된 실제 조회 행 수·출처·개인 기여 제한을 원문과 비교한다.
3. 같은 회사의 다른 공고 두 개와 한 공고의 공유 링크를 보내 결과 두 묶음과 중복 한 건이 표시되는지 확인한다. 이미지 전용 공고에서는 최종 문안의 업무와 필수·우대 조건을 포스터의 해당 행과 비교한다.
