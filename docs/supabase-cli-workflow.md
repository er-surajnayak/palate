# Supabase CLI Workflow & Phase 2B Readiness

## Local Status

- **Installed CLI:** `supabase 2.24.3` (`/opt/homebrew/bin/supabase`)
- **Docker Local Stack:** Intentionally avoided on this machine; local PostgreSQL 17 (`postgresql@17`) is used for Phase 2A development and isolated integration testing.
- **Auth / Network Check:** `supabase projects list` currently fails with `tls: failed to verify certificate: x509: "api.supabase.com" certificate is not trusted` (requires one-time `supabase login` / `SUPABASE_ACCESS_TOKEN` and resolving TLS trust before cloud operations).

## CLI-First Workflow for Phase 2B

1. **Authenticate (one-time human step):**
   ```bash
   supabase login
   # or set SUPABASE_ACCESS_TOKEN in shell (never commit!)
   ```
2. **Create & Link Project:**
   ```bash
   supabase projects create palate-prod --org-id <ORG_ID> --region ap-south-1
   supabase link --project-ref <PROJECT_REF>
   ```
3. **Database Connectivity & Migrations:**
   - Set `DATABASE_URL=postgresql+psycopg://postgres.<REF>:<PASS>@<HOST>:5432/postgres` in `.env` (or deployment secrets).
   - Apply migrations via `.venv/bin/alembic upgrade head` (or `supabase db push` for Supabase-managed SQL/RLS policies).
4. **Authentication & Storage (Phase 2B):**
   - Configure Supabase Auth providers and JWT claims (`restaurant_id`) via Management API / CLI config.
   - Provision private storage bucket (`menu-uploads`) for raw menu images/PDFs/spreadsheets, storing only `storage_refs` in PostgreSQL `ingestion_jobs`.

## Operations Requiring Management API or One-Time Manual Intervention

- Initial account login (`supabase login` / generating `SUPABASE_ACCESS_TOKEN`).
- Organization creation, billing tier selection, or paid plan upgrades.
- Configuring third-party OAuth client secrets (Google/Apple) if enabled in Phase 2B.
