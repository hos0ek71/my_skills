#!/usr/bin/env bash
set +x
set -euo pipefail
umask 077
(( $# <= 1 )) || exit 64

case "${1:-default}" in
    --help|-h)
        printf '%s\n' 'Usage: ./scripts/security-check.sh [--quick|--full|--history|--help]' \
            'default: tracked tree, dependency advisories and offline MCP checks' \
            '--quick: tracked secrets, privacy, workflow lint and shell lint' \
            '--full: default plus Git history and offline Semgrep' \
            '--history: secret detectors on local Git refs and reflogs where supported' \
            'Exit 0 passes selected checks, 1 findings/failures, 2 unavailable checks, 64 bad arguments.'
        exit 0 ;;
    default|--quick|--full|--history) mode="${1:-default}" ;;
    *) printf '%s\n' 'Invalid mode. See --help.' >&2; exit 64 ;;
esac
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
scratch="$(mktemp -d "${TMPDIR:-/tmp}/my-skiils-security.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
export GITLEAKS_CONFIG="$PWD/security/gitleaks.toml"
export GIT_NO_REPLACE_OBJECTS=1
failed=0
unavailable=0

tool() {
    local label=$1 code=0
    shift
    if ! command -v "$1" >/dev/null 2>&1; then
        printf '  UNAVAILABLE %s (%s missing)\n' "$label" "$1"
        unavailable=1
        return
    fi
    "$@" >"$scratch/tool.log" 2>&1 || code=$?
    if (( code == 0 )); then
        printf '  PASS %s\n' "$label"
    else
        printf '  FAIL %s (exit %s, output withheld)\n' "$label" "$code"
        if [[ $label == TruffleHog* && $code == 183 ]]; then
            python security/truffle_review.py "$scratch/tool.log" 2>/dev/null || true
        fi
        failed=1
    fi
}

skip() { printf '  SKIPPED %s (%s mode)\n' "$1" "$mode"; }

snapshot() {
    mkdir "$scratch/source"
    python - "$scratch/source" <<'PY'
import shutil, subprocess, sys
from pathlib import Path
root = Path(sys.argv[1])
for entry in filter(None, subprocess.check_output(["git", "ls-files", "--stage", "-z"]).split(b"\0")):
    meta, raw = entry.split(b"\t", 1)
    if not meta.startswith((b"100644 ", b"100755 ")):
        continue
    path = Path(raw.decode(errors="surrogateescape"))
    if path.is_file() and not path.is_symlink():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
PY
}

truffle_history() {
    git init --bare -q "$scratch/history.git" &&
        git -C "$scratch/history.git" fetch --no-tags --quiet "$PWD" '+refs/*:refs/*' &&
        trufflehog git --bare --no-verification --no-update --fail --json --concurrency=2 "file://$scratch/history.git"
}

mcp_inventory() {
    local output="$scratch/mcp-tools.json"
    JOB_SEARCH_DATA="$scratch/scanner-state" JOB_SEARCH_INBOX="$scratch/scanner-inbox" \
        PYTHONPATH="job-serch/mcp_server:workout-mcp" python - "$output" <<'PY'
import asyncio
import json
import sys
from pathlib import Path

from backend.mcp_server import create_server
from backend.neon_service import NeonWorkoutService
from server import TOOLS, runner

try:
    workout = asyncio.run(create_server(NeonWorkoutService(None)).list_tools())
    tools = [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in [*TOOLS, *workout]]
    Path(sys.argv[1]).write_text(json.dumps({"tools": tools}), encoding="utf-8")
finally:
    runner.close()
PY
}

shellcheck_tracked() {
    git ls-files -z '*.sh' | xargs -0 shellcheck --format=json
}

mcp_checks() {
    export JOB_SEARCH_DATA="$scratch/job-state" JOB_SEARCH_INBOX="$scratch/job-inbox"
    export JOB_SEARCH_CONFIG_FILE="$scratch/nonexistent.json"
    mkdir -m 700 "$JOB_SEARCH_INBOX"
    unset JOB_SEARCH_DEV_MCP_TOKEN JOB_SEARCH_NOTION_SOURCES JOB_SEARCH_OAUTH_ISSUER \
        JOB_SEARCH_OAUTH_RESOURCE JOB_SEARCH_OAUTH_SUBJECT JOB_SEARCH_OAUTH_JWKS_URL \
        DATABASE_URL WORKOUT_OAUTH_ISSUER WORKOUT_MCP_RESOURCE_URL WORKOUT_MODE WORKOUT_TEST_POSTGRES_DSN
    python -m unittest discover -s job-serch/mcp_server -p 'test_server_contract.py' &&
        python -m unittest discover -s job-serch/mcp_server -p 'test_http_events.py' &&
        PYTHONPATH=workout-mcp python -m unittest discover -s workout-mcp/tests -p 'test_oauth.py' &&
        PYTHONPATH=workout-mcp python -m unittest discover -s workout-mcp/tests -p 'test_web.py'
}

printf '%s\n' '[1/7] Secret Scanning'
if [[ $mode != --history ]]; then
    tool 'Tracked snapshot' snapshot
    tool 'Gitleaks tracked files' gitleaks dir --redact=100 --no-banner --max-archive-depth=2 "$scratch/source"
fi
if [[ $mode == --history || $mode == --full ]]; then
    if [[ $(git rev-parse --is-shallow-repository) == true ]]; then
        printf '%s\n' '  UNAVAILABLE complete history (shallow checkout)'
        unavailable=1
    fi
    tool 'Gitleaks Git refs and reflogs' gitleaks git --redact=100 --no-banner --log-opts='--all --reflog --full-history -m' .
    if command -v trufflehog >/dev/null 2>&1; then
        tool 'TruffleHog Git refs' truffle_history
    else
        printf '%s\n' '  UNAVAILABLE TruffleHog (trufflehog missing)'
        unavailable=1
    fi
fi

printf '%s\n' '[2/7] 개인정보 검사'
if [[ $mode == --history ]]; then skip 'tracked privacy'; else
    tool 'Tracked privacy' python security/privacy_gate.py
fi

printf '%s\n' '[3/7] Python 정적 분석'
if [[ $mode == --quick || $mode == --history ]]; then skip 'Bandit'; else
    tool 'Bandit medium/high' bandit -q -l -l -r job-serch workout-mcp plugins
fi
if [[ $mode == --full ]]; then
    tool 'Semgrep local policy' semgrep scan --metrics=off --disable-version-check --jobs=2 --error --config security/semgrep.yml
fi

printf '%s\n' '[4/7] 의존성 취약점 검사'
if [[ $mode == --quick || $mode == --history ]]; then skip 'dependencies and license inventory'; else
    tool 'pip-audit Job Search' pip-audit -r job-serch/mcp_server/requirements.txt
    tool 'pip-audit Workout and browser tests' pip-audit -r workout-mcp/requirements.txt -r workout-mcp/requirements-test.txt
    tool 'pip-audit document plugins' pip-audit -r plugins/requirements.txt
    tool 'Installed Python license metadata' pip-licenses --partial-match --fail-on=UNKNOWN --format=json
fi

printf '%s\n' '[5/7] GitHub Actions 검사'
if [[ $mode == --history ]]; then skip 'zizmor'; else
    tool 'zizmor medium/high' zizmor --offline --persona pedantic --min-severity medium .github/workflows
fi

printf '%s\n' '[6/7] MCP 보안 검사'
if [[ $mode == --quick || $mode == --history ]]; then skip 'offline MCP contracts'; else
    tool 'Offline MCP auth and contracts' mcp_checks
    tool 'MCP launcher message boundary' node --test security/test_launcher.mjs
fi
if [[ $mode == --full ]]; then
    tool 'Isolated descriptor inventory' mcp_inventory
    tool 'Cisco offline YARA descriptor analysis' mcp-scanner --analyzers yara --log-level error \
        --format summary static --tools "$scratch/mcp-tools.json"
    tool 'TruffleHog tracked files' trufflehog filesystem --no-verification --no-update \
        --fail --json --concurrency=2 "$scratch/source"
fi

printf '%s\n' '[7/7] Shell 스크립트 검사'
if [[ $mode == --history ]]; then skip 'ShellCheck'; elif command -v shellcheck >/dev/null 2>&1; then
    tool 'ShellCheck tracked scripts' shellcheck_tracked
else
    printf '%s\n' '  UNAVAILABLE ShellCheck (shellcheck missing)'
    unavailable=1
fi

printf '%s\n' 'Reviewed false positives are documented in security/FINDINGS.md.'
(( failed == 0 )) || exit 1
(( unavailable == 0 )) || exit 2
