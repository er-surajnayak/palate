# Phase 6 deployment proposal

Planning only. Phase 5D live acceptance and GitHub review remain prerequisites.

## Pilot topology and resource budget

Reuse the dedicated Palate Supabase development project for rehearsals.
Confirm a free Oracle Compute allocation and regional capacity before making
any changes. Start sizing at 2 OCPUs, 8 GB RAM and 50 GB boot storage for a
single host. Build the Next.js production bundle in CI for the target CPU
architecture. Verify native dependencies on ARM before choosing an ARM shape.

Run a TLS reverse proxy in front of three supervised services.

| Service | Configuration |
| --- | --- |
| Next.js | Production build and start on loopback 3000. Serve the dashboard and customer PWA on the approved domain. |
| FastAPI | Uvicorn on loopback 8000, one process initially for process-local throttling. Route /api/ to it with SSE buffering disabled. |
| Ingestion | Separate private process running python -m backend.app.workers.ingestion_worker --loop --poll-interval 2. Start with one worker. |

Use an existing approved domain with DNS pointing at the host. Permit public
HTTPS and HTTP certificate challenges only. Restrict administrative access
to approved sources. Redirect HTTP to HTTPS. Use a single public origin and
set NEXT_PUBLIC_API_BASE_URL at build time. Forward X-Palate-Session-Token
without logging it. Disable caching, request body capture, raw URL logging
and tracing payloads for conversation traffic, including rejected legacy URLs.
Verify that the proxy preserves Cache-Control and Referrer-Policy headers.

## Configuration and database

Set PALATE_ENV=production, PALATE_ENABLE_DEV_AUTH=false, PALATE_STORAGE_BACKEND=supabase
and PALATE_CORS_ORIGINS to the exact HTTPS origin. Supply SUPABASE_URL,
SUPABASE_PROJECT_REF, SUPABASE_STORAGE_BUCKET, SUPABASE_ANON_KEY,
SUPABASE_SERVICE_ROLE_KEY, DATABASE_URL and GEMINI_API_KEY through protected
runtime configuration. Keep server credentials out of JS, images and CI logs.
Use a restricted application database role, TLS with verified certificates
and a compatible Supabase session pooler. Reserve separate direct migration
access. Start with small connection pools and cap total API and worker
connections below the verified project limit. Verify JWKS, RLS, private
storage and cross-tenant rejection before enabling pilot access.

## Release, monitoring and recovery

1. Record current version, Alembic head and approved menu revision. Verify
   0004_phase5a_requests, its cascade, session/request uniqueness and RLS.
   Take an encrypted logical backup plus private object inventory and backups.
   Test restoration in isolation. Verify provider retention and available
   storage before choosing the backup schedule. Target daily backups and
   seven daily copies subject to approved capacity.
2. Stage immutable versioned artifacts. Test /health, /ready, worker progress,
   header authentication, SSE, duplicate replay and all six real-menu turns.
   Test mobile reload, offline reconnect and availability changes on Safari.
3. Track aggregate latency percentiles, 429/503 rates, token use, index
   coverage, database saturation, disk, worker backlog and backup age.
   Alert on any safety violation. Pause AI recommendations and preserve menu
   browsing if validation fails. Stop bulk jobs when quota is constrained.
4. Roll back to the last compatible artifact and run smoke tests. For schema
   incompatibility, pause writes and use a reviewed forward repair or restore
   to an isolated database before switching traffic. Verify restored object
   references and recent edits. Avoid automatic destructive downgrades.

## Cost decision

Target incremental spend is ₹0 per month conditional on existing free
allowances covering compute, boot volume, IP, outbound traffic, backups,
Supabase storage, database and Gemini requests. This is a planning assumption.
Actual allowances, domain renewal and regional availability require verification
before provisioning. If any component requires payment, stop for approval.
The single host is a pilot configuration with a single point of failure.

## Phase 5D.2 staging gate

NO-GO pending a connected run of database regressions, live Gemini and
production embedding verification, and the Safari preview. Confirm the
recovery and rollback checks above before exercising deployment templates.
No OCI resources were provisioned during this preflight.
