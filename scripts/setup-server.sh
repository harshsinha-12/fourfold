#!/bin/bash
# One-time setup on a Debian or Ubuntu server: run from the copied repository.
set -e
repo="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo"
root=""; [ "$(id -u)" -eq 0 ] || root="sudo"
$root apt-get update
$root apt install -y python3 python3-venv cron
rm -rf .venv
python3 -m venv .venv
./.venv/bin/pip install -q -e ".[dev]"
./.venv/bin/python -m pytest -q

settings="$HOME/.config/fourfold/env"
if [ -f "$settings" ]; then chmod 600 "$settings"; set -a; . "$settings"; set +a; fi
if [ -z "$ANTHROPIC_API_KEY" ] || [ -z "$FOURFOLD_AI_USD_INR" ]; then
  echo "Put ANTHROPIC_API_KEY and FOURFOLD_AI_USD_INR in $settings, then run this again." >&2
  exit 1
fi
./.venv/bin/python -c 'from fourfold import ai; ai.require_working_cli(); print("Claude answers")'

# A real run also shows whether NSE accepts downloads from this server.
scripts/autorun.sh

# Cron uses the server's clock, so set it to India.
$root ln -sf /usr/share/zoneinfo/Asia/Kolkata /etc/localtime
echo Asia/Kolkata | $root tee /etc/timezone >/dev/null
$root systemctl enable --now cron 2>/dev/null || $root service cron start
$root systemctl restart cron 2>/dev/null || true
{ crontab -l 2>/dev/null | grep -v 'fourfold-run' || true
  echo "30 8 * * * /bin/bash '$repo/scripts/autorun.sh' >/dev/null 2>&1 # fourfold-run"
  echo "0 21 * * * /bin/bash '$repo/scripts/autorun.sh' >/dev/null 2>&1 # fourfold-run"
} | crontab -
echo "Installed. Check with: crontab -l"
