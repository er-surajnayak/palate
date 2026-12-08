.PHONY: setup db-start db-stop db-check migrate test test-integration evaluate dev status

PYTHON := .venv/bin/python
PYTEST := .venv/bin/pytest
ALEMBIC := .venv/bin/alembic
PG_ISREADY := /opt/homebrew/opt/postgresql@17/bin/pg_isready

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

test:
	@$(PYTEST) -v -k "not postgres_integration"

test-integration:
	@$(PYTEST) -v

evaluate:
	@$(PYTHON) -m experiments.phase2a_db_evaluation

dev: db-check migrate
	@echo "Phase 2A local PostgreSQL environment is ready. (FastAPI & Next.js dev servers will be added in Phases 2B/3.)"

status:
	@echo "=== Palate Environment Status ==="
	@$(PYTHON) --version
	@$(PG_ISREADY) -h localhost -p 5432 || true
	@$(ALEMBIC) current || true
	@which supabase >/dev/null && supabase --version || echo "supabase CLI not found"
