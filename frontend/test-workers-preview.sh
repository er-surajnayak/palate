#!/usr/bin/env bash
set -euo pipefail

# Synthetic credentials and endpoints. Requires a completed OpenNext build.
origin=http://127.0.0.1:8799
password=synthetic-preview-password-only
./node_modules/.bin/wrangler dev --local --ip 127.0.0.1 --port 8799 \
  --var "PALATE_STAGING_PUBLIC_ORIGIN:$origin" \
  --var 'PALATE_STAGING_API_ORIGIN:https://backend.example' \
  --var "PALATE_STAGING_PASSWORD:$password" \
  --var 'PALATE_STAGING_PROXY_TOKEN:synthetic-preview-token-not-a-real-secret' &
preview_pid=$!
trap 'kill "$preview_pid" 2>/dev/null || true' EXIT

for attempt in {1..40}; do
  if curl --noproxy 127.0.0.1 -s --max-time 2 -o /dev/null "$origin/login"; then
    break
  fi
  sleep 1
done
for route in /login /dashboard /m/cafe-stories-dev /sw.js; do
  denied=$(curl --noproxy 127.0.0.1 -sS --max-time 10 -o /dev/null -w '%{http_code}' "$origin$route")
  allowed=$(curl --noproxy 127.0.0.1 -sS --max-time 10 -u "tester:$password" -o /dev/null -w '%{http_code}' "$origin$route")
  printf '%s anonymous=%s tester=%s\n' "$route" "$denied" "$allowed"
  test "$denied" = 401
  test "$allowed" = 200
done
