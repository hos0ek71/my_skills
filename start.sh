#!/usr/bin/env bash
set +x
set -euo pipefail

if [[ $# -eq 1 && ( $1 == "--help" || $1 == "-h" ) ]]; then
    cat <<'HELP'
사용법
  ./start.sh              main을 안전하게 갱신하고 Job Search MCP 실행
  ./start.sh --no-update  현재 체크아웃의 코드로 실행
  ./start.sh --check      로컬 환경과 설치된 의존성 검사
  ./start.sh --test       격리된 환경에서 MCP 서버와 하네스 테스트
  ./start.sh --help       사용법 출력
HELP
    exit 0
fi

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' '오류 — Python 3.10 이상을 설치하고 python3를 PATH에 추가하세요.' >&2
    exit 1
fi

exec python3 -I -B "$root/job-serch/mcp_server/start_mcp.py" "$@"
