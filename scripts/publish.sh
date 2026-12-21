#!/bin/bash
# Upload the dashboard page, and nothing else, to Vercel. Needs a one-time `vercel login`.
set -e
repo="$(cd "$(dirname "$0")/.." && pwd)"
page="${FOURFOLD_OUTPUT:-${FOURFOLD_DATA:-$repo/data}/fourfold}/paper/index.html"
site="$HOME/.config/fourfold/site/fourfold-dashboard"   # the folder name becomes the project name
[ -f "$page" ] || { echo "No dashboard yet: run scripts/autorun.sh first" >&2; exit 1; }
mkdir -p "$site"
cp "$page" "$site/index.html"
vercel deploy "$site" --prod --yes
touch "$site/../enabled"   # from now on each daily run publishes too
