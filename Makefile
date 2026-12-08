.PHONY: setup db-start db-stop db-check migrate api worker frontend-setup frontend frontend-build frontend-lint frontend-test dev test test-api test-integration evaluate auth-check storage-check status

PYTHON := .venv/bin/python
PYTEST := .venv/bin/pytest
ALEMBIC := .venv/bin/alembic
UVICORN := .venv/bin/uvicorn
PG_ISREADY := $(shell command -v brew >/dev/null 2>&1 && brew --prefix postgresql@17 >/dev/null 2>&1 && echo "$$(brew --prefix postgresql@17)/bin/pg_isready" || command -v pg_isready)

setup:
	@test -d .venv || uv venv --python 3.12 .venv
	@uv pip install --python $(PYTHON) -r requirements.txt
	@./scripts/setup_local_postgres.sh

db-start:
	@brew services start postgresql@17
	@sleep 2
	@$(PG_ISREADY) -h localhost -p 5432

db-stop:
	@brew services stop postgresql@17

db-check:
	@$(PG_ISREADY) -h localhost -p 5432
	@$(PYTHON) -c "from dotenv import dotenv_values; import psycopg; v=dotenv_values('.env'); [print(k, 'OK:', psycopg.connect(v[k].replace('postgresql+psycopg://','postgresql://',1)).execute('SELECT current_database(), current_user').fetchone()) for k in ('DATABASE_URL','TEST_DATABASE_URL') if v.get(k)]"

migrate:
	@$(ALEMBIC) upgrade head
	@$(ALEMBIC) current

api: db-check migrate
	@$(UVICORN) backend.app.api.main:app --host 127.0.0.1 --port 8000 --reload

worker: db-check migrate
	@$(PYTHON) -m backend.app.workers.ingestion_worker

frontend-setup:
	@cd frontend && npm install

frontend:
	@cd frontend && npm run dev

frontend-build:
	@cd frontend && npm run build

frontend-lint:
	@cd frontend && npm run lint

frontend-test:
	@cd frontend && npx playwright test

dev: db-check migrate
	@echo "Starting Palate API (8000), worker, and Next.js dashboard (3000)..."
	@trap 'kill 0' EXIT; \
		$(UVICORN) backend.app.api.main:app --host 127.0.0.1 --port 8000 & \
		$(PYTHON) -m backend.app.workers.ingestion_worker & \
		(cd frontend && npm run dev) & \
		wait

test:
	@$(PYTEST) -v -k "not postgres_integration and not phase2b_api"

test-api:
	@$(PYTEST) -v tests/test_phase2b_api.py

test-integration:
	@$(PYTEST) -v

evaluate:
	@$(PYTHON) -m experiments.phase2a_db_evaluation

auth-check:
	@$(PYTHON) -c "from backend.app.core.config import get_settings; s=get_settings(); print('SUPABASE_URL configured:', bool(s.supabase_url), '| DEV_AUTH:', s.palate_enable_dev_auth)"
	@supabase --version || true

storage-check:
	@$(PYTHON) -c "from backend.app.core.config import get_settings; s=get_settings(); print('Storage backend:', s.palate_storage_backend, '| Local dir:', s.palate_local_storage_dir, '| Bucket:', s.supabase_storage_bucket)"

status:
	@echo "=== Palate Environment Status ==="
	@$(PYTHON) --version
	@node --version
	@$(PG_ISREADY) -h localhost -p 5432 || true
	@$(ALEMBIC) current || true
	@which supabase >/dev/null && supabase --version || echo "supabase CLI not found"
