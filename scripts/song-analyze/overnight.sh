#!/bin/bash
# Усі непідтверджені пісні за ніч на Mac (overnight.py). Mac не засинає, поки працює; перервали — запустіть знову, зроблене пропуститься.
#   bash scripts/song-analyze/overnight.sh         — усі
#   bash scripts/song-analyze/overnight.sh --dry   — лише показати список
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"; H="$HOME/.grace-analyzer"
[ -f "$H/env" ] && [ -x "$HOME/grace-analyzer/bin/python" ] || { echo "Аналізатор на цьому Mac ще не встановлено — спершу: bash scripts/song-analyze/install-mac.sh"; exit 1; }
if pgrep -f 'overnight\.py' >/dev/null; then echo "Уже працює — журнал: $H/overnight.log"; exit 0; fi
set -a; . "$H/env"; set +a
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH" GRACE_WORK="$H/work" GRACE_MODELS="$H/models" PYTHONUNBUFFERED=1
[ -d "$REPO/node_modules" ] || (cd "$REPO" && npm ci --silent)
cd "$HERE" && exec caffeinate -dimsu "$HOME/grace-analyzer/bin/python" overnight.py "$@" 2>&1 | tee -a "$H/overnight.log"
