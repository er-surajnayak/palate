# Palate by NayakLabs

**Palate** is an AI-powered conversational restaurant menu platform delivered as a mobile-first PWA.

## Current Status (Phase 2A Complete)

- **Universal Multimodal Ingestion:** Supports images (`.jpg`, `.jpeg`, `.png`, `.webp` via Gemini), text/scanned/mixed PDFs (`pymupdf`), CSV, Excel (`.xlsx` via `openpyxl`), JSON, and typed manual operations.
- **Intelligent Update Engine:** Stable persistent item IDs, non-destructive nested updates, conflict/ambiguity resolution, atomic & idempotent change-set application.
- **PostgreSQL Persistence & Lifecycle:** Multi-tenant SQLAlchemy 2.0 + Psycopg 3 + Alembic schema (`restaurants`, `menus`, `menu_revisions` JSONB snapshots, `menu_item_index`, `ingestion_jobs`, `menu_change_sets`, `audit_logs`) with `Import → Draft → Review → Approved → Published` lifecycle and auditable rollback.

## Quickstart (CLI-First)

```bash
# 1. Idempotent setup (venv + deps + local PostgreSQL 17 dev/test DBs + .env)
make setup

# 2. Apply Alembic migrations
make migrate

# 3. Start FastAPI backend & async ingestion worker
make api
make worker

# 4. Run unit tests, API tests, or full integration suite
make test
make test-api
make test-integration

# 5. Run Phase 2A / 2B evaluations & diagnostics
make evaluate
make auth-check
make storage-check
make status
```

## Documentation

- [AGENTS.md](AGENTS.md) — Permanent CLI-first & security rules
- [docs/DEVELOPMENT_LOG.md](docs/DEVELOPMENT_LOG.md) — Phase-by-phase engineering log & actual test results
- [docs/phase1-architecture.md](docs/phase1-architecture.md) — Ingestion & update engine architecture
- [docs/phase2a-database-architecture.md](docs/phase2a-database-architecture.md) — PostgreSQL schema & ER diagram
- [docs/supabase-cli-workflow.md](docs/supabase-cli-workflow.md) — Supabase CLI workflow for Phase 2B
