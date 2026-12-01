#!/usr/bin/env bash
set +x
set -euo pipefail

# Compatibility entry point; the service owns its launcher.
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exec "$root/job-serch/start.sh" "$@"
