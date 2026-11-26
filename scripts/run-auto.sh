#!/bin/bash
# 無人の 1 周: scan.py で候補を拾い、候補があるときだけ claude -p に処理させる。
# launchd・cron から呼ぶ。引数は scan.py にそのまま渡す（例: --query-extra 'subject:テスト'）。
# 候補が無い周は LLM を呼ばない。claude -p に許すのは、この skill のスクリプトと読み取りだけ。
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
STATE="${SAD_STATE_DIR:-$HOME/.local/state/schedule-autodraft}"
CONFIG="${SAD_CONFIG:-$HOME/.config/schedule-autodraft/config.json}"
mkdir -p "$STATE"
log() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }

if [ ! -f "$CONFIG" ]; then
  log "設定ファイルがありません: ${CONFIG}（SKILL.md の「設定」を見て作ってください）"
  exit 1
fi

# 二重起動を防ぐ
LOCK="$STATE/run.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  log "前の周がまだ動いています。今回は見送ります"
  exit 0
fi
trap 'rmdir "$LOCK"' EXIT

CAND="$STATE/candidates.json"
python3 "$SKILL_DIR/scripts/scan.py" "$@" > "$CAND"
N=$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["candidates"]))' "$CAND")
if [ "$N" = "0" ]; then
  log "候補なし"
  exit 0
fi
log "候補 ${N} 件。claude -p で処理します"

S="$SKILL_DIR/scripts"
PROMPT="$(sed -e "s#{{SKILL_DIR}}#$SKILL_DIR#g" -e "s#{{CAND}}#$CAND#g" -e "s#{{CONFIG}}#$CONFIG#g" "$SKILL_DIR/references/auto-prompt.md")"

cd "$STATE"
# 権限は次の 4 つで締める。
#  - --setting-sources project: 利用者の settings.json の allow を読まない（cwd の $STATE には設定が無い）
#  - --tools Bash,Read: 使える道具を 2 つに絞る（Write・Edit・WebFetch などは存在しない）
#  - Read は skill と状態のフォルダの中だけ、Bash は下の 5 つの形だけ
#  - --strict-mcp-config: MCP のサーバーを読まない
claude -p "$PROMPT" \
  --setting-sources project \
  --strict-mcp-config \
  --no-session-persistence \
  --tools "Bash,Read" \
  --permission-mode dontAsk \
  --allowedTools "Read(/$SKILL_DIR/**)" \
                 "Read(/$STATE/**)" \
                 "Read(/$CONFIG)" \
                 "Bash(python3 $S/slots.py:*)" \
                 "Bash(python3 $S/hold.py create:*)" \
                 "Bash(python3 $S/hold.py list:*)" \
                 "Bash(python3 $S/draft.py:*)" \
                 "Bash(python3 $S/scan.py mark:*)" \
  --output-format text > "$STATE/last-run.txt" 2>&1 || log "claude -p が失敗しました（$STATE/last-run.txt）"

cat "$STATE/last-run.txt"
# 結果の 1 行目を通知に出す（macOS）
if command -v osascript >/dev/null; then
  MSG="$(head -n 1 "$STATE/last-run.txt" | tr -d '"\\' | cut -c1-120)"
  osascript -e "display notification \"$MSG\" with title \"日程調整の下書き\"" || true
fi
