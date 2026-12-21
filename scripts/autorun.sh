#!/bin/bash
# The paper run, for launchd or by hand. Safe to repeat: it only adds what is new.
repo="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:$PATH"
# Optional secrets, kept outside the repository: ANTHROPIC_API_KEY and FOURFOLD_AI_USD_INR.
settings="$HOME/.config/fourfold/env"
if [ -f "$settings" ]; then set -a; . "$settings"; set +a; fi
log="$HOME/Library/Logs/fourfold.log"
backups="$HOME/fourfold-backups"
ledger="${FOURFOLD_OUTPUT:-${FOURFOLD_DATA:-$repo/data}/fourfold}/paper/ledger.sqlite"

fail() {
  /usr/bin/osascript -e "display notification \"$1 See Library/Logs/fourfold.log\" with title \"Fourfold\"" >/dev/null 2>&1
  echo "$1" | tee -a "$log" >&2
  exit 1
}

echo "== $(date '+%F %T %Z')" >> "$log"
/usr/bin/caffeinate -i ./.venv/bin/python -m fourfold monthly 2>&1 | tee -a "$log"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail "Run failed."
if [ -f "$ledger" ]; then
  mkdir -p "$backups" && /usr/bin/sqlite3 "$ledger" ".backup '$backups/ledger-$(date +%F).sqlite'" \
    || fail "Ledger backup failed."
fi
if [ -f "$HOME/.config/fourfold/site/enabled" ]; then
  "$repo/scripts/publish.sh" >> "$log" 2>&1 || fail "Publishing the dashboard failed."
fi
