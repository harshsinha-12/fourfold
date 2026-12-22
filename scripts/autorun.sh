#!/bin/bash
# The paper run on your own machine, for launchd (macOS), cron or by hand. Safe to repeat: it only adds what is new.
repo="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:$PATH"
# Optional secrets, kept outside the repository: OPENAI_API_KEY and FOURFOLD_AI_USD_INR.
settings="$HOME/.config/fourfold/env"
if [ -f "$settings" ]; then set -a; . "$settings"; set +a; fi
case "$(uname)" in Darwin) log="$HOME/Library/Logs/fourfold.log" ;; *) log="$HOME/fourfold.log" ;; esac
backups="$HOME/fourfold-backups"
ledger="${FOURFOLD_OUTPUT:-${FOURFOLD_DATA:-$repo/data}/fourfold}/paper/ledger.sqlite"

# Optional monitor (HEALTHCHECK_URL): it emails when runs fail or stop happening.
ping() { [ -z "${HEALTHCHECK_URL:-}" ] || curl -fsS -m 10 --retry 3 -o /dev/null "$HEALTHCHECK_URL${1:-}" || true; }

fail() {
  if command -v osascript >/dev/null; then
    osascript -e "display notification \"$1 See Library/Logs/fourfold.log\" with title \"Fourfold\"" >/dev/null 2>&1
  fi
  echo "$1" | tee -a "$log" >&2
  ping /fail
  exit 1
}

echo "== $(date '+%F %T %Z')" >> "$log"
awake=""
command -v caffeinate >/dev/null && awake="caffeinate -i"   # keep a Mac awake for the run
$awake ./.venv/bin/python -m fourfold monthly 2>&1 | tee -a "$log"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail "Run failed."
if [ -f "$ledger" ]; then
  mkdir -p "$backups" && ./.venv/bin/python -c 'import sqlite3, sys
sqlite3.connect(sys.argv[1]).backup(sqlite3.connect(sys.argv[2]))' "$ledger" "$backups/ledger-$(date +%F).sqlite" \
    || fail "Ledger backup failed."
fi
ping
