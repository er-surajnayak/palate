#!/usr/bin/env bash
set -euo pipefail

# Dynamically discover Homebrew PostgreSQL 17 paths
if command -v brew >/dev/null 2>&1 && brew --prefix postgresql@17 >/dev/null 2>&1; then
  PG_BIN="$(brew --prefix postgresql@17)/bin"
  PSQL_BIN="${PG_BIN}/psql"
  PG_ISREADY_BIN="${PG_BIN}/pg_isready"
else
  PSQL_BIN="$(command -v psql)"
  PG_ISREADY_BIN="$(command -v pg_isready)"
fi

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

# Reuse existing password from .env without passing secrets in process argv or rotating existing credentials
APP_PASS=$(python3 - "$ENV_FILE" "$APP_ROLE" <<'PY'
from pathlib import Path
import secrets, sys, urllib.parse

env_path = Path(sys.argv[1])
role = sys.argv[2]
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE_URL="):
            url = line.split("=", 1)[1].strip()
            parsed = urllib.parse.urlparse(url)
            if parsed.username == role and parsed.password:
                print(parsed.password)
                sys.exit(0)
print(secrets.token_hex(20))
PY
)

ROLE_EXISTS=$("$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='${APP_ROLE}';")
if [[ "$ROLE_EXISTS" != "1" ]]; then
  # Pass password via stdin SQL rather than process arguments
  printf "CREATE ROLE %s WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '%s';\n" "$APP_ROLE" "$APP_PASS" \
    | "$PSQL_BIN" -h "$DB_HOST" -p "$DB_PORT" -d postgres -v ON_ERROR_STOP=1 >/dev/null
  echo "Created restricted PostgreSQL role '${APP_ROLE}'."
else
  echo "PostgreSQL role '${APP_ROLE}' already exists (credentials preserved)."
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

python3 - "$ENV_FILE" "$APP_ROLE" "$APP_PASS" "$DB_HOST" "$DB_PORT" "$DEV_DB" "$TEST_DB" <<'PY'
from pathlib import Path
import sys

env_path = Path(sys.argv[1])
role, pw, host, port, dev_db, test_db = sys.argv[2:8]
dev_url = f"postgresql+psycopg://{role}:{pw}@{host}:{port}/{dev_db}"
test_url = f"postgresql+psycopg://{role}:{pw}@{host}:{port}/{test_db}"

lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
out = []
seen_dev = False
seen_test = False
for line in lines:
    if line.startswith("DATABASE_URL="):
        out.append(line)  # Preserve existing DATABASE_URL without rotating
        seen_dev = True
    elif line.startswith("TEST_DATABASE_URL="):
        out.append(line)  # Preserve existing TEST_DATABASE_URL
        seen_test = True
    else:
        out.append(line)
if not seen_dev:
    out.append(f"DATABASE_URL={dev_url}")
if not seen_test:
    out.append(f"TEST_DATABASE_URL={test_url}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

chmod 600 "$ENV_FILE"
echo "Verified ${ENV_FILE} permissions (600) and local DB URLs (credentials hidden)."

PYTHON_BIN=".venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="python3"
fi
"$PYTHON_BIN" - <<'PY'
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
