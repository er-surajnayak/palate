.PHONY: setup db-start db-stop db-check migrate api worker frontend-setup frontend frontend-build frontend-lint frontend-test dev mobile-preview pwa-https-preview test test-api test-integration check evaluate auth-check storage-check status supabase-check supabase-setup cloud-migrate cloud-test cloud-status ai-eval-setup ai-eval-smoke ai-eval-full-context ai-eval-structured ai-eval-hybrid ai-eval-adaptive ai-eval-all ai-eval-report ai-backend-test ai-chat-smoke ai-sync-embeddings ai-eval-resume ai-e2e-eval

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

mobile-preview: db-check migrate
	@LAN_IP=$$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || ifconfig | awk '/inet / && $$2 != "127.0.0.1" {print $$2; exit}'); \
	if [ -z "$$LAN_IP" ]; then echo "ERROR: Could not detect local Wi-Fi IP address."; exit 1; fi; \
	echo "Detected Mac LAN IP: $$LAN_IP"; \
	$(PYTHON) -m scripts.seed_mobile_preview; \
	node scripts/mobile_preview_qr.mjs "$$LAN_IP" "cafe-stories-dev"; \
	echo "Starting LAN-accessible Palate dev preview (Wi-Fi only; PALATE_ENV=local)..."; \
	trap 'kill 0' EXIT; \
	PALATE_ENV=local \
	PALATE_ENABLE_DEV_AUTH=true \
	PALATE_STORAGE_BACKEND=local \
	PALATE_CORS_ORIGINS="http://localhost:3000,http://127.0.0.1:3000,http://$$LAN_IP:3000" \
		$(UVICORN) backend.app.api.main:app --host 0.0.0.0 --port 8000 & \
	$(PYTHON) -m backend.app.workers.ingestion_worker & \
	(cd frontend && PALATE_LAN_IP="$$LAN_IP" NEXT_PUBLIC_API_BASE_URL="http://$$LAN_IP:8000" npx next dev --webpack --hostname 0.0.0.0 --port 3000) & \
	wait

pwa-https-preview: db-check migrate frontend-build
	@echo "Starting production PWA preview (PALATE_ENABLE_DEV_AUTH=false, Serwist /sw.js active)."
	@echo "To expose over HTTPS for iOS Add-to-Home-Screen testing, run in another terminal:"
	@echo "  cloudflared tunnel --url http://127.0.0.1:3000"
	@trap 'kill 0' EXIT; \
	PALATE_ENV=production \
	PALATE_ENABLE_DEV_AUTH=false \
	PALATE_STORAGE_BACKEND=local \
		$(UVICORN) backend.app.api.main:app --host 127.0.0.1 --port 8000 & \
	(cd frontend && npm run start -- --port 3000) & \
	wait

test:
	@$(PYTEST) -v -k "not postgres_integration and not phase2b_api"

test-api:
	@$(PYTEST) -v tests/test_phase2b_api.py

test-integration:
	@$(PYTEST) -v

check:
	@$(PYTEST) -v
	@cd frontend && npm run lint && npm run build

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

supabase-check:
	@env -u HTTPS_PROXY -u HTTP_PROXY -u https_proxy -u http_proxy supabase projects list
	@$(PYTHON) -c "from dotenv import dotenv_values; c=dotenv_values('.env'); print('SUPABASE_PROJECT_REF:', c.get('SUPABASE_PROJECT_REF','<unset>'), '| SUPABASE_URL:', c.get('SUPABASE_URL','<unset>'), '| HOSTED_DB_SET:', bool(c.get('HOSTED_DATABASE_URL')))"

supabase-setup:
	@bash -c 'set -a && source .env && set +a && test "$$SUPABASE_PROJECT_REF" = "sshcnvnhtcmxeyxuwnru" && echo "$$HOSTED_DATABASE_URL" | grep -q "sshcnvnhtcmxeyxuwnru" || { echo "ERROR: Project identity guard failed (expected Palate ref sshcnvnhtcmxeyxuwnru)."; exit 1; }'
	@$(PYTHON) scripts/configure_supabase_rls.py
	@$(PYTHON) -c "import httpx; from dotenv import dotenv_values; c=dotenv_values('.env'); u=c['SUPABASE_URL']; k=c['SUPABASE_SERVICE_ROLE_KEY']; h={'Authorization':f'Bearer {k}','apikey':k,'Content-Type':'application/json'}; r=httpx.get(f'{u}/storage/v1/bucket/menu-uploads',headers=h,timeout=15); print('Bucket menu-uploads:', 'OK' if r.status_code==200 else httpx.post(f'{u}/storage/v1/bucket',headers=h,json={'id':'menu-uploads','name':'menu-uploads','public':False,'file_size_limit':20971520},timeout=15).status_code)"

cloud-migrate:
	@bash -c 'set -a && source .env && set +a && test "$$SUPABASE_PROJECT_REF" = "sshcnvnhtcmxeyxuwnru" && echo "$$HOSTED_DATABASE_URL" | grep -q "sshcnvnhtcmxeyxuwnru" || { echo "ERROR: Project identity guard failed."; exit 1; } && DATABASE_URL="$$HOSTED_DATABASE_URL" $(ALEMBIC) upgrade head && DATABASE_URL="$$HOSTED_DATABASE_URL" $(ALEMBIC) current'
	@$(PYTHON) scripts/configure_supabase_rls.py

cloud-test:
	@bash -c 'set -a && source .env && set +a && test "$$SUPABASE_PROJECT_REF" = "sshcnvnhtcmxeyxuwnru" && echo "$$HOSTED_DATABASE_URL" | grep -q "sshcnvnhtcmxeyxuwnru" || { echo "ERROR: Project identity guard failed."; exit 1; }'
	@RUN_CLOUD_TESTS=1 $(PYTEST) -v tests/test_supabase_live.py

cloud-status:
	@bash -c 'set -a && source .env && set +a && $(PYTHON) -c "import os, httpx, psycopg; u=os.environ[\"SUPABASE_URL\"]; a=os.environ[\"SUPABASE_ANON_KEY\"]; db=os.environ[\"HOSTED_DATABASE_URL\"].replace(\"postgresql+psycopg://\",\"postgresql://\",1); print(\"Auth health:\", httpx.get(f\"{u}/auth/v1/health\", headers={\"apikey\":a}, timeout=15).status_code); print(\"JWKS keys:\", len(httpx.get(f\"{u}/auth/v1/.well-known/jwks.json\", timeout=15).json().get(\"keys\",[]))); conn=psycopg.connect(db, connect_timeout=10); print(\"Hosted DB:\", conn.execute(\"SELECT current_database(), (SELECT version_num FROM alembic_version LIMIT 1)\").fetchone()); conn.close()"'

ai-eval-setup:
	@df -h .
	@$(PYTHON) -c "import google.genai, pydantic; print('Phase 4A deps OK')"

ai-eval-smoke:
	@$(PYTHON) -m experiments.phase4a.runner --arch all --limit 6

ai-eval-full-context:
	@$(PYTHON) -m experiments.phase4a.runner --arch full_context

ai-eval-structured:
	@$(PYTHON) -m experiments.phase4a.runner --arch structured

ai-eval-hybrid:
	@$(PYTHON) -m experiments.phase4a.runner --arch hybrid

ai-eval-adaptive:
	@$(PYTHON) -m experiments.phase4a.runner --arch adaptive_hybrid

ai-eval-all:
	@$(PYTHON) -m experiments.phase4a.runner --arch all
	@$(PYTHON) -m experiments.phase4a.runner --enrichment

ai-eval-report:
	@$(PYTHON) -m experiments.phase4a.runner --report

ai-backend-test:
	@$(PYTEST) -v tests/test_phase4b_conversations.py

ai-sync-embeddings:
	@$(PYTHON) -m experiments.phase4b_live_eval --slug cafe-stories-dev --sync-embeddings

ai-chat-smoke:
	@$(PYTHON) -m experiments.phase4b_live_eval --slug cafe-stories-dev --live-chat

ai-eval-resume:
	@$(PYTHON) -m experiments.phase4a.runner --arch adaptive_hybrid --limit 10

ai-e2e-eval: ai-backend-test ai-sync-embeddings ai-chat-smoke
