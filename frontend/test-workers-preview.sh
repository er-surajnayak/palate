#!/usr/bin/env bash
set -euo pipefail

# Synthetic endpoints. Requires a completed OpenNext build.
origin=http://127.0.0.1:8799
./node_modules/.bin/wrangler dev --local --ip 127.0.0.1 --port 8799 \
  --var "PALATE_STAGING_PUBLIC_ORIGIN:$origin" \
  --var 'PALATE_STAGING_API_ORIGIN:https://backend.example' \
  --var 'PALATE_STAGING_PROXY_TOKEN:synthetic-preview-token-not-a-real-secret' &
preview_pid=$!
trap 'kill "$preview_pid" 2>/dev/null || true' EXIT

for attempt in {1..40}; do
  if curl --noproxy 127.0.0.1 -s --max-time 2 -o /dev/null "$origin/login"; then
    break
  fi
  sleep 1
done
for route in / /login /m/cafe-stories-dev /sw.js; do
  status=$(curl --noproxy 127.0.0.1 -sS --max-time 10 -o /dev/null -w '%{http_code}' "$origin$route")
  printf '%s status=%s\n' "$route" "$status"
  test "$status" = 200
done
