# Palate by NayakLabs

**Palate** is an AI-powered conversational restaurant menu platform delivered as a mobile-first PWA.

## Current Status (Phase 2C Complete)

- **Universal Multimodal Ingestion:** Supports images (`.jpg`, `.jpeg`, `.png`, `.webp` via Gemini), text/scanned/mixed PDFs (`pymupdf`), CSV, Excel (`.xlsx` via `openpyxl`), JSON, and typed manual operations.
- **Intelligent Update Engine:** Stable persistent item IDs, non-destructive nested updates, conflict/ambiguity resolution, atomic & idempotent change-set application.
- **PostgreSQL Persistence & FastAPI v1:** Multi-tenant SQLAlchemy 2.0 + Psycopg 3 + Alembic schema, JWT/JWKS auth + RBAC, PostgreSQL-backed async ingestion worker, private storage, and public customer API.
- **Restaurant Dashboard (Next.js + IBM Carbon):** App Router + TypeScript strict mode + `@carbon/react` + TanStack Query + React Hook Form + Zod + QR code export + Playwright E2E.

## Quickstart (CLI-First)

```bash
# 1. Idempotent setup (venv + deps + local PostgreSQL 17 dev/test DBs + .env)
make setup

# 2. Apply Alembic migrations
make migrate

# 3. Start FastAPI backend, worker & Next.js dashboard together
make dev

# Or run individually:
make api
make worker
make frontend

# 4. Run backend & frontend tests
make test
make test-api
make test-integration
make frontend-build
make frontend-lint
make frontend-test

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
