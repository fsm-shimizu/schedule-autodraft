#!/bin/bash
# run-auto.sh を launchd に登録する（macOS）。
#   install-launchd.sh            15 分ごとに登録する
#   install-launchd.sh 600        10 分ごとに登録する（秒）
#   install-launchd.sh --uninstall  登録を外す
set -euo pipefail

LABEL="local.schedule-autodraft"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$HOME/Library/Logs/schedule-autodraft.log"
DOMAIN="gui/$(id -u)"

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "外しました: ${LABEL}"
  exit 0
fi

INTERVAL="${1:-900}"
case "$INTERVAL" in ''|*[!0-9]*) echo "間隔は秒の整数で指定してください" >&2; exit 1 ;; esac

CONFIG="${SAD_CONFIG:-$HOME/.config/schedule-autodraft/config.json}"
[ -f "$CONFIG" ] || { echo "先に設定ファイルを作ってください: $CONFIG" >&2; exit 1; }
command -v gwscli >/dev/null || [ -x "$HOME/.local/bin/gwscli" ] || { echo "gwscli が見つかりません" >&2; exit 1; }
command -v claude >/dev/null || [ -x "$HOME/.local/bin/claude" ] || { echo "claude（Claude Code）が見つかりません" >&2; exit 1; }

mkdir -p "$HOME/Library/LaunchAgents" "$(dirname "$LOG")"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$SKILL_DIR/scripts/run-auto.sh</string>
  </array>
  <key>StartInterval</key><integer>$INTERVAL</integer>
  <key>RunAtLoad</key><false/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "登録しました: ${LABEL}（${INTERVAL} 秒ごと）"
echo "ログ: $LOG"
echo "外すとき: bash $SKILL_DIR/scripts/install-launchd.sh --uninstall"
