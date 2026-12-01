#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
# Optional on a shared development machine; use any existing local lock file.
if [[ -n "${ARTS_NATIVE_LEASE:-}" ]]; then
    exec 9<"$ARTS_NATIVE_LEASE"
    if ! flock -n 9; then
        printf '%s\n' 'Native lease busy. Try the CPU smoke after it is released.' >&2
        exit 77
    fi
fi
awk '/^MemAvailable:/ { print; adequate = $2 >= 4700000 } END { exit !adequate }' /proc/meminfo || exit 77
export QT_QPA_PLATFORM=offscreen
export PYTHONPATH="$PWD/src"
if [[ "${1:-}" == "--followup" ]]; then
    shift
    exec python3 -B -u tests/integration/followup.py "$@"
fi
exec python3 -B -u tests/integration/smoke.py "$@"
