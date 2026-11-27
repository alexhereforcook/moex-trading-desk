#!/bin/zsh
# Install (or reinstall) the launchd job for the live option quote recorder.
#   ops/install_record_options.sh            install and load
#   ops/install_record_options.sh --remove   unload and delete
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=com.tradingdesk.record-options
DST="$HOME/Library/LaunchAgents/$LABEL.plist"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
if [[ "${1:-}" == "--remove" ]]; then rm -f "$DST"; echo "removed $LABEL"; exit 0; fi
mkdir -p "$HOME/Library/Logs/trading-desk" "$HOME/Library/LaunchAgents"
sed -e "s|__REPO__|$REPO|g" -e "s|__HOME__|$HOME|g" "$REPO/ops/com.tradingdesk.record-options.plist" > "$DST"
plutil -lint "$DST"
launchctl bootstrap "gui/$(id -u)" "$DST"
echo "loaded $LABEL; logs in ~/Library/Logs/trading-desk/"
