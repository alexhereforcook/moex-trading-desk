#!/bin/zsh
# launchd entry point for the live option quote recorder (see ops/com.tradingdesk.record-options.plist).
# Commits data/live_options on the evening run only, so the history gets one commit per day.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3
export SSL_CERT_FILE="$("$PY" -m certifi)"
cd "$REPO" || exit 1
args=()
[[ $(date +%H) -ge 18 ]] && args+=(--commit)
echo "=== $(date '+%Y-%m-%d %H:%M:%S') record_options ${args[*]:-}"
exec "$PY" -m strategies.data.record_options "${args[@]}"
