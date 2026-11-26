---
name: job-search
description: "첨부한 채용공고 HTML을 Notion 지원 이력과 취업 기준으로 검증하여 지원순위 및 평가근거 CSV를 생성하거나 기존 CSV를 비교할 때 사용."
---
# ChatGPT 채용공고 검색
원본 job-serch 스킬의 ChatGPT 어댑터. 원본은 이 스킬 디렉터리의 source/job-serch 아래에 동일한 구조로 포함한다.
전체 검색은 source/job-serch/SKILL.md, AGENTS.md, harness/SKILL.md, harness/README.md를 먼저 읽는다. 필요한 하위 SKILL.md와 references도 읽는다. 원본 하네스가 우선한다.
1. 첨부 HTML을 실제 파일로 확보한다. 없으면 요청한다. 현재 환경에서 Python 3.10+ 실행, 파일 접근, 네트워크 수집 가능 여부와 Notion 읽기 도구를 확인한다. 원본 스크립트가 실행 가능한 경로에 존재하는지 확인한다. 스킬 파일 읽기만으로 실행 가능하다고 가정하지 않는다.
2. Notion 연결 도구로 지원 목록 데이터 소스 00000000-0000-4000-8000-000000000101, 취업 기준 00000000-0000-4000-8000-000000000102, 경험 증빙 00000000-0000-4000-8000-000000000103 를 조회한다. 스키마와 페이지네이션을 확인하고 실제 행 수 및 출처를 기록한다. 지원 회사 이름 배열을 applied.json으로 저장한다. 읽기 전용. 기존 Codex CLI 도구 이름은 현재 연결 도구에 맞춰 매핑한다.
3. job-search MCP 도구 7개가 실제 연결되어 있고 health_check 및 파일 왕복 검증이 완료된 경우 우선 MCP를 사용한다. 첨부 HTML의 개인정보 및 외부 전송 승인 여부 확인 후 upload_inputs에 호스트가 제공하는 실제 파일 참조 배열, 지원 회사 목록, 검증된 Notion 조회 범위를 전달한다. download_url을 만들어내거나 원본 HTML을 모델이 재구성하지 않는다. notion_scope는 반드시 실제 조회 수를 `지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N` 형식으로 전달한다(지원목록 수와 applied 배열 길이 일치). FILE_HOST_NOT_APPROVED는 호스트 검증 후 운영자 설정이 필요하며, FILE_REFERENCE_NOT_RESOLVED는 실제 첨부파일 전달 실패로 간주한다. 허용 호스트를 임의로 추가하거나 다운로드 URL을 추측하지 않는다. 반환된 run_id, 파일 수, SHA256을 보존하고 start_pipeline → get_run_status를 호출한다. awaiting_judgments 상태에서 get_review_batches로 모든 배치와 미수집 목록을 마지막 페이지까지 읽는다. 최종 판정은 finalize_pipeline에 전달하고 get_run_status로 검증한다. download_results의 정확한 바이트 페이지를 순서대로 복원하고 SHA256을 검증한 뒤 실제 파일이 확보된 경우에만 링크한다. 연결·파일 전송·상태 조회·결과 복원이 미지원이면 성공으로 간주하지 않는다. 서버는 저장소 job-serch/mcp_server/README.md에 명시된 검증 절차를 따른다.
3a. MCP가 연결되지 않은 경우 로컬 네트워크 및 원본 스크립트 실행이 가능하면 새 작업 디렉터리에서 원본 harness/run.py start를 실행한다. 불가능하면 저장소의 job-serch/harness/REMOTE.md에 따라 GitHub Actions 원격 실행 경로를 사용한다. 원격 probe, 입력 전달, start 실행, artifact 회수 가능 여부를 실제 확인한다. 연결 도구에 workflow dispatch 또는 파일 전달 기능이 없다면 사용자에게 필요한 수동 단계를 명시하고 중단한다. 원본 HTML에는 로그인 정보나 개인정보가 포함될 수 있으므로 검토·최소화 및 사용자 승인 없이 GitHub에 업로드하지 않는다. 모든 stage exit code, manifest, row coverage를 확인한다. 수집 실패나 접근 차단은 우회하지 않는다.
4. 모든 배치와 unavailable.md를 읽고 원본 output-format.md에 따라 모든 row_id에 대해 판정.json을 작성한다. 미열람 공고는 추정 채점하지 않는다.
5. start와 동일한 실행 경로를 사용한다. MCP 실행이면 위 3번의 finalize_pipeline 및 download_results를 사용한다. 그 외 경로에서는 아래 원본 CLI 절차를 적용한다. 원격 실행이면 start run ID의 artifact와 동일한 소스 revision을 사용하고, 검토된 judgments.json을 전달한다. harness/run.py finalize 및 status를 실제 실행하고 SHA, 행 수, 근거 연결, 상태를 검증한다. complete/partial/failed를 구분하고 실제 존재하는 CSV만 링크한다. Notion 또는 실행 환경이 없으면 정확한 차단 원인을 알리고 중단한다. 임의 CSV 생성으로 대체하지 않는다.
6. 검증된 순위 CSV를 전달한 뒤 순위권에 한해 jobplanet-ratings/SKILL.md를 읽고 평점을 조사한다. 평점은 채팅 표로만 전달한다.
CSV 비교만 요청하면 source/job-serch/compare-job-list-csv/SKILL.md와 원본 스크립트를 사용한다.
ChatGPT 예약 실행에서 스킬/Notion/파일/실행 도구가 모두 접근 가능한지는 별도 검증해야 한다. 자동 실행이나 설치 성공을 가정하지 않는다.
