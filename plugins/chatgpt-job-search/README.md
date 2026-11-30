# ChatGPT Job Search

Package this directory with `plugin.json` at its root. The skill uses the connected Job Search MCP v11 and authorized Notion. It also ships the canonical harness scripts for supported local execution clients. The source update and the MCP connection refresh are separate operations.

See the [Mac setup and recovery guide](../../job-serch/mcp_server/README.md) and [pipeline verification report](../../job-serch/PIPELINE-V10.md). The [remote runner guide](../../job-serch/harness/REMOTE.md) documents the older opt-in CI path for authorized, minimized inputs. Real HTML and Notion content stay out of the repository.

## 원클릭 실행

앱의 기본 요청은 `open_job_search` 실행 화면을 연다. **전체 분석 시작** 버튼이 MCP Apps `ui/message`로 고정 작업 요청을 전달한다. 앱 선택만으로 도구 호출이 시작되지 않는 호스트에서는 기본 추천 요청을 선택해 화면을 연다. 별도 작업 지시를 입력할 필요는 없다. 실행 한도 및 Events 지원은 기존과 같으며, 전달 성공이 CSV 생성 성공을 의미하지 않는다.
