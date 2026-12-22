#!/bin/bash
# The paper run in the cloud. State lives in a private Cloudflare R2 bucket; see README.
#   seed  upload this machine's data once          down  fetch it
#   run   the monthly command                      up    save it back, with a dated ledger copy
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo"
data="${FOURFOLD_DATA:-$repo/data}"
python="${PYTHON:-python3}"
[ -x "$repo/.venv/bin/python" ] && python="$repo/.venv/bin/python"
if [ -z "${REMOTE:-}" ]; then
  : "${R2_ACCOUNT_ID:?}" "${R2_ACCESS_KEY_ID:?}" "${R2_SECRET_ACCESS_KEY:?}" "${R2_BUCKET:?}"
  export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
  export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID" RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
  export RCLONE_CONFIG_R2_ENDPOINT="https://$R2_ACCOUNT_ID.r2.cloudflarestorage.com"
  REMOTE="r2:$R2_BUCKET"
fi
# Rebuilt on every run or meaningless elsewhere, so never stored.
keep=(--filter "- *.part" --filter "- *.sqlite-journal" --filter "- /fourfold/paper/built-*/**"
      --filter "- /fourfold/paper/build.json" --filter "- /fourfold/paper/monthly.lock"
      --filter "+ /raw/**" --filter "+ /manual/**" --filter "+ /manual_price/**" --filter "+ /fourfold/paper/**"
      --filter "- **")
ledger="fourfold/paper/ledger.sqlite"
# rclone takes the first filter that matches, so a caller's extra filters go before the shared ones.
copy() { rclone copy "$1" "$2" "${@:3}" "${keep[@]}" --transfers 32 --checkers 32 --fast-list --stats-one-line --stats 30s; }
in_cloud() { [ -n "$(rclone lsf "$REMOTE/$1" --max-depth 1 2>/dev/null | head -1)" ]; }

case "${1:-}" in
  seed)
    # Once the cloud has a ledger, it and everything published from it are the real ones.
    if in_cloud "$ledger"; then
      echo "The cloud already has a ledger: uploading market data and CSVs only."
      copy "$data" "$REMOTE" --filter "- /fourfold/paper/**"
    else
      copy "$data" "$REMOTE"
    fi ;;
  down)
    # An empty bucket would start a second, fresh contest. Stop instead.
    in_cloud raw || { echo "No data in the bucket. Run scripts/cloud.sh seed first." >&2; exit 1; }
    copy "$REMOTE" "$data" ;;
  run)
    "$python" -m fourfold monthly ;;
  up)
    if [ -f "$data/$ledger" ]; then
      # Opening it through SQLite also finishes any interrupted write.
      "$python" -c 'import sqlite3, sys
sqlite3.connect(sys.argv[1]).backup(sqlite3.connect(sys.argv[2]))' "$data/$ledger" "$data/ledger-backup.sqlite"
      rclone copyto "$data/ledger-backup.sqlite" "$REMOTE/backups/ledger-$(TZ=Asia/Kolkata date +%F).sqlite"
      rm "$data/ledger-backup.sqlite"
    fi
    copy "$data" "$REMOTE"
    # A cleared audit alert must disappear from the cloud too.
    [ -f "$data/fourfold/paper/audit-alert.txt" ] || rclone deletefile "$REMOTE/fourfold/paper/audit-alert.txt" 2>/dev/null || true ;;
  *)
    echo "usage: $0 seed|down|run|up" >&2
    exit 2 ;;
esac
