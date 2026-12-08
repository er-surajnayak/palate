#!/usr/bin/env bash
set -euo pipefail

PSQL_BIN="${PSQL_BIN:-/opt/homebrew/opt/postgresql@17/bin/psql}"
PG_ISREADY_BIN="${PG_ISREADY_BIN:-/opt/homebrew/opt/postgresql@17/bin/pg_isready}"
DB_HOST="${PGHOST:-localhost}"
DB_PORT="${PGPORT:-5432}"
APP_ROLE="${PALATE_DB_ROLE:-palate_app}"
DEV_DB="${PALATE_DEV_DB:-palate_dev}"
TEST_DB="${PALATE_TEST_DB:-palate_test}"
ENV_FILE=".env"

if ! "$PG_ISREADY_BIN" -h "$DB_HOST" -p "$DB_PORT" >/dev/null 2>&1; then
  echo "Starting PostgreSQL 17 via Homebrew..."
  brew services start postgresql@17 >/dev/null
  sleep 2
fi

"$PG_ISREADY_BIN" -h "$DB_HOST" -p "$DB_PORT"

# Generate or reuse password from .env without ever printing it
EXISTING_URL=""
if [[ -f "$ENV_FILE" ]]; then
  EXISTING_URL=$(grep -E '^DATABASE_URL=' "$ENV_FILE" | head -n1 | cut -d= -f2- || true)
fi

if [[ -n "$EXISTING_URL" ]] && [[ "$EXISTING_URL" == *"${APP_ROLE}:"* ]]; then
  APP_PASS=$(python3 -c 'import urllib.parse, sys; u=urllib.parse.urlparse(sys.argv[1]); print(u.password or "")' "$EXISTING_URL")
else
  APP_PASS=$(openssl rand -hex 20)
fi

ROLE_EXISTS=$("$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='${APP_ROLE}';")
if [[ "$ROLE_EXISTS" != "1" ]]; then
  "$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -v ON_ERROR_STOP=1 \
    -c "CREATE ROLE ${APP_ROLE} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '${APP_PASS}';" >/dev/null
  echo "Created restricted PostgreSQL role '${APP_ROLE}'."
else
  "$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -v ON_ERROR_STOP=1 \
    -c "ALTER ROLE ${APP_ROLE} WITH PASSWORD '${APP_PASS}';" >/dev/null
  echo "Verified existing PostgreSQL role '${APP_ROLE}'."
fi

for DB_NAME in "$DEV_DB" "$TEST_DB"; do
  DB_EXISTS=$("$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}';")
  if [[ "$DB_EXISTS" != "1" ]]; then
    "$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -v ON_ERROR_STOP=1 \
      -c "CREATE DATABASE ${DB_NAME} OWNER ${APP_ROLE};" >/dev/null
    echo "Created database '${DB_NAME}' owned by '${APP_ROLE}'."
  else
    echo "Database '${DB_NAME}' already exists (preserved)."
  fi
done

DEV_URL="postgresql+psycopg://${APP_ROLE}:${APP_PASS}@${DB_HOST}:${DB_PORT}/${DEV_DB}"
TEST_URL="postgresql+psycopg://${APP_ROLE}:${APP_PASS}@${DB_HOST}:${DB_PORT}/${TEST_DB}"

python3 - "$ENV_FILE" "$DEV_URL" "$TEST_URL" <<'PY'
from pathlib import Path
import sys

env_path = Path(sys.argv[1])
dev_url = sys.argv[2]
test_url = sys.argv[3]

lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
out = []
seen_dev = False
seen_test = False
for line in lines:
    if line.startswith("DATABASE_URL="):
        out.append(f"DATABASE_URL={dev_url}")
        seen_dev = True
    elif line.startswith("TEST_DATABASE_URL="):
        out.append(f"TEST_DATABASE_URL={test_url}")
        seen_test = True
    else:
        out.append(line)
if not seen_dev:
    out.append(f"DATABASE_URL={dev_url}")
if not seen_test:
    out.append(f"TEST_DATABASE_URL={test_url}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

echo "Updated ${ENV_FILE} with DATABASE_URL and TEST_DATABASE_URL (credentials hidden)."

# Verify connectivity as restricted role without printing credentials
PYTHON_BIN=".venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="python3"
fi
"$PYTHON_BIN" - <<'PY'
import os
from pathlib import Path
from dotenv import dotenv_values
import psycopg

vals = dotenv_values(".env")
for key in ("DATABASE_URL", "TEST_DATABASE_URL"):
    url = vals[key].replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), current_user;")
            db, user = cur.fetchone()
            print(f"Verified connection ({key}): database={db}, user={user}")
PY
