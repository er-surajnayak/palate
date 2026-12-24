# Palate by NayakLabs

**Palate** is an AI-powered conversational restaurant menu platform delivered as a mobile-first PWA.

## Current Status (Phase 3 Complete)

- **Universal Multimodal Ingestion:** Supports images (`.jpg`, `.jpeg`, `.png`, `.webp` via Gemini), text/scanned/mixed PDFs (`pymupdf`), CSV, Excel (`.xlsx` via `openpyxl`), JSON, and typed manual operations.
- **Intelligent Update Engine:** Stable persistent item IDs, non-destructive nested updates, conflict/ambiguity resolution, atomic & idempotent change-set application.
- **PostgreSQL Persistence & FastAPI v1:** Multi-tenant SQLAlchemy 2.0 + Psycopg 3 + Alembic schema, JWT/JWKS auth + RBAC, PostgreSQL-backed async ingestion worker, private storage, and public customer API.
- **Restaurant Dashboard (Next.js + IBM Carbon):** App Router + TypeScript strict mode + `@carbon/react` + TanStack Query + React Hook Form + Zod + QR code export + Playwright E2E.
- **Customer Mobile PWA (`/m/[slug]`):** Tailwind CSS + Framer Motion + Serwist offline PWA, QR entry (`?menu=` & `?table=`), search/dietary/budget filters, dish detail bottom sheets, deterministic meal shortlist, and Ask Palate UI foundation.
- **Live Supabase Cloud Integration:** Dedicated free-tier Mumbai project with hosted PostgreSQL, RLS across all public tables, GoTrue Auth/JWKS, and private Storage.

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

# 4. Run unified quality gate & tests
make check
make test-integration
make cloud-test
make frontend-test

# 5. Local Wi-Fi iPhone preview & production HTTPS PWA preview
make mobile-preview
make pwa-https-preview

# 6. Cloud & local diagnostics
make supabase-check
make cloud-status
make status
```

## Documentation

- [Product Requirements Document](docs/PRD.md)
- [System Architecture](docs/architecture/SYSTEM_ARCHITECTURE.md)
- [Database Architecture](docs/architecture/DATABASE_ARCHITECTURE.md)
- [AI and RAG Architecture](docs/architecture/AI_AND_RAG_ARCHITECTURE.md)
- [User Flows](docs/architecture/USER_FLOWS.md)
- [Documentation Index](docs/README.md)
- [AGENTS.md](AGENTS.md) — Permanent CLI-first & security rules
- [docs/DEVELOPMENT_LOG.md](docs/DEVELOPMENT_LOG.md) — Phase-by-phase engineering log & actual test results
- [docs/phase1-architecture.md](docs/phase1-architecture.md) — Ingestion & update engine architecture
- [docs/phase2a-database-architecture.md](docs/phase2a-database-architecture.md) — PostgreSQL schema & ER diagram
- [docs/supabase-cli-workflow.md](docs/supabase-cli-workflow.md) — Supabase CLI workflow for Phase 2B
