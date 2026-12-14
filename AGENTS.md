# Palate — Engineering & Infrastructure Rules (`AGENTS.md`)

These rules apply permanently across all development phases of **Palate by NayakLabs**.

## Core Operating Principles

1. **CLI-First & API-First:** Prefer official CLI tools (`brew`, `psql`, `alembic`, `supabase`, `gh`, `uv`) and programmatic APIs over manual browser dashboard operations.
2. **Inspect Before Installing:** Always inspect existing installations, services, ports, and virtual environments before installing or upgrading dependencies.
3. **Automate Repetitive Tasks:** Encapsulate setup, database lifecycle, migrations, testing, and evaluation in reusable scripts and `Makefile` targets.
4. **Idempotent Setup:** Every setup, database provisioning, and migration script must be safe to run multiple times without destroying existing data.
5. **Minimal Human Intervention:** Request human intervention only for authentication/login, unavailable credentials, required permissions, destructive operations, or financial commitments.
6. **Zero Credential Exposure:** Never print, log, or commit API keys, database passwords, connection strings, or private restaurant datasets to terminal output or Git.
7. **No Unapproved Paid Infrastructure:** Never provision paid cloud resources or upgrade service tiers without explicit user approval.
8. **Synchronized Development Log:** Update `docs/DEVELOPMENT_LOG.md` after every development phase with actual implemented features, files, dependencies, test results, limitations, and next steps.

## Development Ownership

Antigravity is the sole implementation agent responsible for frontend, backend,
AI, database, infrastructure, and testing on the unified `main` workspace.
ChatGPT handles architecture planning, GitHub review, and phase approval.
Live, cached, and simulated measurements are recorded separately. Phase 6 targets
restricted staging on Cloudflare Workers with OpenNext, a Render free web
service, existing Supabase, and optional Gemini. Run ingestion from an operator
machine during test windows. Provisioning and public access require explicit user
authorization. Keep staging deployments behind passing CI and verify the
Workers Free runtime limits before release.

### Working Agreement

1. Work from the primary repository checkout (`/Users/surajnayak/palate`) unless
   a separate feature branch is explicitly requested.
2. When backend OpenAPI schemas change, regenerate `frontend/openapi.json` and
   `frontend/src/lib/api-types.ts` and document the compatibility impact.
3. Keep changes focused and locally verified. Obtain explicit approval before
   committing or pushing. Never force-push. Request GitHub review before Phase 6.
4. Keep `.env` files, credentials, private menu datasets, generated test
   artifacts, and session tokens excluded from Git.
5. Before handoff, record changed files, commands run, actual results, known
   limitations, and acceptance status in `docs/DEVELOPMENT_LOG.md`.
