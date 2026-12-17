#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
for script in scripts/*.sh macos/*.sh; do
  [[ -f "$script" ]] || continue
  bash -n "$script"
done
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s web -v
if command -v node >/dev/null; then node --check web/static/app.js; fi
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  docker compose --env-file .env.example config -q
else
  echo "Docker Compose unavailable: config validation skipped." >&2
fi
