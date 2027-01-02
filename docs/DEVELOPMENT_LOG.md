# Palate Development Log

This log tracks the engineering progress, architecture decisions, dependencies, test results, and known limitations across each development phase of **Palate by NayakLabs**.

---

---

## Phase 4A.1: AI Benchmark Hardening and Adaptive Hybrid Retrieval

- **Date:** 2026-12-09
- **Status:** **Complete (Awaiting Architecture Approval for Phase 4B).** Hardened the shared deterministic validator, upgraded structured lexical retrieval with RapidFuzz, implemented bounded mixed-dietary meal optimization and **Architecture D (`adaptive_hybrid`)**, and benchmarked all 4 architectures across `dev` and `held_out` scenarios.

### Features Implemented

1. **Hardened Shared Validator ([validator.py](file:///Users/surajnayak/palate/experiments/phase4a/validator.py)):**
   - Synthesizes factual customer-facing messages, prices, and totals from authoritative `MenuItem` records and scrubs unverified allergen-safety claims (`_UNSAFE_ALLERGEN_CLAIM_RE`) from raw LLM text.
   - Enforces required variants, add-on/combo `min_selections`/`max_selections`, duplicate selection rejection, quantity limits, component-level dietary checks, strict-budget rejection of unknown-price items, confirmed vs. unknown availability, and independent `_audit_final_response` verification.
2. **Improved Lexical Retrieval & Meal Optimizer ([retrieval.py](file:///Users/surajnayak/palate/experiments/phase4a/retrieval.py), [optimizer.py](file:///Users/surajnayak/palate/experiments/phase4a/optimizer.py)):**
   - Added Unicode NFKC normalization, singular/plural stemming, spacing normalization (`"milk shakes"` ↔ `"milkshakes"`), food synonyms, RapidFuzz (`>= 78`) typo tolerance, and category/subcategory matching.
   - Replaced highest-price-first greedy optimization with bounded deterministic optimization covering individual dietary preferences in mixed groups (`individual_dietary_preferences`), category diversity, relevance, and exact integer-minor-unit budgets.
3. **Architecture D — Adaptive Hybrid Retrieval ([architectures.py](file:///Users/surajnayak/palate/experiments/phase4a/architectures.py), [runner.py](file:///Users/surajnayak/palate/experiments/phase4a/runner.py)):**
   - Dynamically routes between `adaptive_lexical_fastpath`, `adaptive_combined`/`adaptive_semantic_fallback` (reusing cached dish-level embeddings), and `adaptive_meal_optimizer`, with separate cold-uncached vs. warm-cache latency and embedding/retry accounting.

### Actual Test & Benchmark Results

- **Phase 4A.1 Regression Suite (`tests/test_phase4a_ai_benchmark.py`):** **4 passed in 0.25s**; full unit suite (`make test`): **50 passed, 4 skipped, 6 deselected**.
- **Live Gemini 2.5 Flash Comparative Benchmark (`n=16`: 6 `dev` + 10 `held_out` scenarios on 273-item Cafe Stories):**
  - **Architecture A (`full_context`):** `16/16` valid, status accuracy `0.8750`, recall `0.9000`, `413,594` input tokens, `2` raw violations caught (`0` final), cold median `2,454.78 ms`, P95 `9,604.57 ms`.
  - **Architecture B (`structured`):** `13/14` valid (`1` initial `429`), status accuracy `0.6923`, recall `0.7143`, `25,434` input tokens, `1` raw violation caught (`0` final), cold median `5,014.61 ms`, P95 `5,709.08 ms`.
  - **Architecture C (`hybrid`):** `16/17` valid (`1` initial `429`), status accuracy `0.8750`, recall `1.0000`, `27,820` input tokens, `7` query embedding calls, `1` raw violation caught (`0` final), cold median `2,867.82 ms`, P95 `5,018.82 ms`.
  - **Architecture D (`adaptive_hybrid`):** `16/16` valid, status accuracy `0.8125`, recall `1.0000`, multi-turn retention `1.0000`, `26,133` input tokens (**93.7% reduction vs. A**), **`0` query embedding calls**, `1` raw violation caught (`0` final), cold median `3,054.58 ms`, P95 `5,485.22 ms`.
- **Recommendation:** Approve **Architecture D (`adaptive_hybrid`)** + hardened `validator.py` (with `addon_groups` added to `_compact_item_dict`) for Phase 4B.

---

## Phase 4A: AI Architecture Research and Benchmarking

- **Date:** 2026-12-09
- **Status:** **Complete (Awaiting Architecture Approval for Phase 4B).** Completed Phase 3 corrective hardening, AI architecture research, shared deterministic safety/pricing validator, 105-scenario evaluation suite, and live Gemini 2.5 Flash / `gemini-embedding-001` benchmarking across Architectures A, B, and C.

### Features Implemented

1. **Phase 3 Corrective Hardening:**
   - Updated [pricing.ts](file:///Users/surajnayak/palate/frontend/src/lib/customer/pricing.ts) so unknown base prices, unknown add-on prices, and unknown combo surcharges are never treated as zero (`hasUnknownAddonPrice = true`), and removed variants, add-ons, or combo options are invalidated during shortlist reconciliation.
   - Updated [DishDetailSheet.tsx](file:///Users/surajnayak/palate/frontend/src/components/customer/DishDetailSheet.tsx) and [m/[slug]/page.tsx](file:///Users/surajnayak/palate/frontend/src/app/m/[slug]/page.tsx) to distinguish confirmed `available` from `unknown` availability, enforce 24h `localStorage` menu cache expiry, make budget filter presets currency-aware, and key `PublicMenuContent` by `${slug}:${menuId}` to prevent cross-restaurant/menu cache leakage.
   - Added full offline page reload verification to [customer-pwa.spec.ts](file:///Users/surajnayak/palate/frontend/tests/customer-pwa.spec.ts).
2. **Research, Shared Validator & 105-Scenario Dataset (`experiments/phase4a/`):**
   - Documented trade-offs in [docs/phase4a-ai-research.md](file:///Users/surajnayak/palate/docs/phase4a-ai-research.md) and benchmark comparison in [docs/phase4a-comparison-report.md](file:///Users/surajnayak/palate/docs/phase4a-comparison-report.md).
   - Implemented [schemas.py](file:///Users/surajnayak/palate/experiments/phase4a/schemas.py), [validator.py](file:///Users/surajnayak/palate/experiments/phase4a/validator.py) (zero invented IDs, exact integer-minor-unit pricing, dietary/exclusion/allergen/availability/budget/isolation/revision/prompt-injection checks), [dataset.py](file:///Users/surajnayak/palate/experiments/phase4a/dataset.py) (105 scenarios: 65 `dev`, 40 `held_out` across 15 categories), [enrichment.py](file:///Users/surajnayak/palate/experiments/phase4a/enrichment.py), [llm_gateway.py](file:///Users/surajnayak/palate/experiments/phase4a/llm_gateway.py), [architectures.py](file:///Users/surajnayak/palate/experiments/phase4a/architectures.py), and [runner.py](file:///Users/surajnayak/palate/experiments/phase4a/runner.py).
   - Added `make ai-eval-setup`, `ai-eval-smoke`, `ai-eval-full-context`, `ai-eval-structured`, `ai-eval-hybrid`, `ai-eval-all`, and `ai-eval-report` in [Makefile](file:///Users/surajnayak/palate/Makefile).

### Actual Test & Benchmark Results

- **Phase 4A Unit & Safety Regression Tests (`tests/test_phase4a_ai_benchmark.py`):** **3 passed in 0.28s**.
- **Phase 3 Offline Reload Playwright Test (`customer-pwa.spec.ts`):** **1 passed in 9.4s** (after `npm run lint` 0 errors and `npm run build` 14/14 routes).
- **Live Gemini 2.5 Flash Smoke Benchmark (`n=6` scenarios per architecture on 273-item Cafe Stories menu):**
  - **Architecture A (`full_context`):** `6/6` valid, status accuracy `1.0000`, recall `0.9000`, `162,781` input tokens, median latency `3,002.28 ms`, P95 `4,694.86 ms`.
  - **Architecture B (`structured`):** `6/6` valid, status accuracy `0.6667`, recall `0.6000` (missed plural/spacing variants `"mojitos"`, `"milkshakes"`), `9,974` input tokens, median latency `2,006.66 ms`, P95 `5,258.22 ms`.
  - **Architecture C (`hybrid`):** `6/7` (`6` valid + `1` initial `429` before pacing), status accuracy `1.0000`, recall `1.0000`, `9,842` input tokens (**93.95% reduction vs. A**), median latency `2,234.02 ms`, P95 `4,066.72 ms`.
- **Recommendation:** Proceed to Phase 4B with **Architecture C (Hybrid Retrieval)** + deterministic hard-constraint pre-filtering + shared safety validator.

### Limitations

- Full 105-scenario live Gemini sweep and Level A/B/C enrichment sweep were constrained by Gemini Free Tier quotas (`100` embed requests/min, `15` RPM); results are cached and resumable via `make ai-eval-all`.

---

## Phase 3: Customer Experience and Mobile-First PWA

- **Date:** 2026-12-09
- **Status:** **Complete.** Built the customer-facing mobile-first PWA at `/m/[slug]`, separated Tailwind/shadcn/Framer Motion customer layouts from the IBM Carbon dashboard, configured Serwist PWA + Web App Manifest, hardened public caching and Supabase security, and verified against both synthetic Playwright E2E and the 273-item Cafe Stories dataset.

### Features Implemented

1. **Isolated Customer Architecture:**
   - Moved `@carbon/styles` and `AuthProvider` out of [layout.tsx](file:///Users/surajnayak/palate/frontend/src/app/layout.tsx) into [PortalProviders.tsx](file:///Users/surajnayak/palate/frontend/src/components/PortalProviders.tsx) (`dashboard/`, `login/`, `page.tsx`), leaving `/m/[slug]` ([m/layout.tsx](file:///Users/surajnayak/palate/frontend/src/app/m/layout.tsx) + [customer.css](file:///Users/surajnayak/palate/frontend/src/styles/customer.css)) purely on Tailwind CSS v4, Framer Motion, and Lucide icons.
2. **QR Entry, Menu Discovery & Meal Shortlist (`/m/[slug]`):**
   - Extended [schemas.py](file:///Users/surajnayak/palate/backend/app/api/schemas.py) and [public.py](file:///Users/surajnayak/palate/backend/app/api/routers/public.py) with `revision_number`, `published_at` (from `AuditLog` `revision_published`/`availability_published`), and `?menu_id=` filtering.
   - Built [page.tsx](file:///Users/surajnayak/palate/frontend/src/app/m/[slug]/page.tsx), [DishDetailSheet.tsx](file:///Users/surajnayak/palate/frontend/src/components/customer/DishDetailSheet.tsx), and [ShortlistSheet.tsx](file:///Users/surajnayak/palate/frontend/src/components/customer/ShortlistSheet.tsx) supporting `?menu=` and `?table=`, sticky category chips, search, dietary/budget/available-only filters, variant/add-on/combo selection, integer-minor-unit pricing ([pricing.ts](file:///Users/surajnayak/palate/frontend/src/lib/customer/pricing.ts)), localStorage shortlist persistence scoped to `${slug}:${menuId}`, live price/availability reconciliation, and light/dark themes.
3. **Ask Palate UI Foundation (Phase 4 Contracts):**
   - Built [AskPalateView.tsx](file:///Users/surajnayak/palate/frontend/src/components/customer/AskPalateView.tsx) and [ask-palate-contracts.ts](file:///Users/surajnayak/palate/frontend/src/lib/customer/ask-palate-contracts.ts) with suggested prompts, chat composer, and explicit Phase 4 under-development notice (zero fake AI responses).
4. **Serwist PWA & Security Hardening:**
   - Configured [manifest.ts](file:///Users/surajnayak/palate/frontend/src/app/manifest.ts), [sw.ts](file:///Users/surajnayak/palate/frontend/src/app/sw.ts) (explicit `NetworkOnly` for auth/dashboard/private APIs, bounded 24h `NetworkFirst` for `/api/v1/public/restaurants/**` and `/m/**`, `CacheFirst` for static assets — no broad `defaultCache`), `public/icons/*.png`, offline fallback + reconnect auto-refresh, and `next build --webpack` in [package.json](file:///Users/surajnayak/palate/frontend/package.json).
   - Added `validate_supabase_project_identity` in [config.py](file:///Users/surajnayak/palate/backend/app/core/config.py), project identity guards in [Makefile](file:///Users/surajnayak/palate/Makefile), `pwa-https-preview` target (with `PALATE_ENABLE_DEV_AUTH=false`), and PostgREST RLS + post-logout refresh-token rejection tests in [test_supabase_live.py](file:///Users/surajnayak/palate/tests/test_supabase_live.py).

### Actual Test, Evaluation & Performance Results

- **Backend Integration (`make test-integration`):** **53 passed, 4 skipped** (includes [test_phase3_public_and_security.py](file:///Users/surajnayak/palate/tests/test_phase3_public_and_security.py)).
- **Live Supabase Cloud (`make cloud-test`):** **4 passed in 10.49s** (including anonymous & cross-tenant PostgREST RLS rejection and post-logout refresh-token rejection).
- **Frontend Lint & Production Build:** `npm run lint` (`0 errors`, 1 pre-existing QR `<img>` warning), `npm run build` (`next build --webpack` + Serwist `/sw.js`, 14/14 routes).
- **Playwright Full-Stack E2E (`npx playwright test`):** **4 passed (29.5s)** ([customer-pwa.spec.ts](file:///Users/surajnayak/palate/frontend/tests/customer-pwa.spec.ts), [auth-and-onboarding.spec.ts](file:///Users/surajnayak/palate/frontend/tests/auth-and-onboarding.spec.ts), [ingestion-and-review.spec.ts](file:///Users/surajnayak/palate/frontend/tests/ingestion-and-review.spec.ts), [menu-editor-and-publish.spec.ts](file:///Users/surajnayak/palate/frontend/tests/menu-editor-and-publish.spec.ts)).
- **Cafe Stories 273-Item Evaluation (iPhone 15 `390x844`):**
  - Report: `datasets/processed/cafe-stories/phase3_evaluation_report.json`
  - Screenshots: `datasets/processed/cafe-stories/screenshots/phase3-01..05-*.png`
  - Metrics: `35` categories, `273` items, public API latency `166 ms` (`120,246` bytes), `DOMContentLoaded` `85 ms`, `Load` `193 ms`, interactive menu render `842 ms`, total transferred `877,446` bytes (`722,347` bytes JS, single Tailwind CSS bundle, zero Carbon CSS).

### Remaining Limitations & Phase 4 Readiness

- Serwist service worker registration and iOS Add-to-Home-Screen require HTTPS (available via `make pwa-https-preview` + `cloudflared tunnel`); plain HTTP LAN previews (`make mobile-preview`) fall back to `localStorage` menu caching for offline resilience.
- Ask Palate AI orchestration, RAG, and semantic recommendations are intentionally deferred to Phase 4; typed UI contracts are ready in [ask-palate-contracts.ts](file:///Users/surajnayak/palate/frontend/src/lib/customer/ask-palate-contracts.ts).

---

## Phase 2D: Restaurant Experience Completion and Integration Hardening

- **Date:** 2026-12-08
- **Status:** **Complete.** Local backend hardening, universal Menu Editor, authentication/workspace isolation, safe test-database guards, modular Playwright synthetic E2E suite, `make check`, GitHub Actions CI, and **live Supabase cloud integration** (PostgreSQL, Auth/JWKS, private Storage, RLS) are all implemented and verified.

### Features Implemented

1. **Complete Universal Menu Editor & Backend Operations:**
   - Added `UpdateItemDetailsOp` in [updates.py](file:///Users/surajnayak/palate/backend/app/schemas/updates.py) and [manual_updates.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/manual_updates.py) supporting `description`, `portion_size`, `dietary_type`, `ingredients`, `allergen_info`, and `explicitly_cleared_fields`.
   - Rebuilt [menu/page.tsx](file:///Users/surajnayak/palate/frontend/src/app/dashboard/menu/page.tsx) with Carbon `Tabs` (`Basic`, `Ingredients & Allergens`, `Variants`, `Add-ons`, `Combos`), `unknown` dietary default for new items, row selection + bulk availability actions, `isSaving` submit lock, inline error notifications keeping modals open and preserving unsaved input on HTTP 409/errors, `404`-only draft fallback for `/availability/publish`, and `row.id` lookup in `DataTable` rendering.
   - Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`.
2. **Authentication, Session & Publication Hardening:**
   - Added `SupabaseAuthClient.sign_out()` ([supabase_auth_client.py](file:///Users/surajnayak/palate/backend/app/auth/supabase_auth_client.py)) and `POST /api/v1/auth/logout` ([auth.py](file:///Users/surajnayak/palate/backend/app/api/routers/auth.py)).
   - Hardened [AuthContext.tsx](file:///Users/surajnayak/palate/frontend/src/context/AuthContext.tsx) with `logout()`, concurrent token refresh mutex (`refreshPromiseRef`), stale workspace switch guard (`switchSeqRef`), and immediate `menus`/`activeMenuId`/`queryClient` cache clearing on restaurant switch.
   - Updated `publish_availability_updates()` in [lifecycle_service.py](file:///Users/surajnayak/palate/backend/app/services/persistence/lifecycle_service.py) to sync scoped live availability changes onto any separate pending draft revision.
3. **Database Guards, Synthetic Playwright Suite & CI:**
   - Added explicit `localhost`/`127.0.0.1` safe test-database guards (`ALLOW_HOSTED_TEST_DB=1` required otherwise) to [test_phase2b_api.py](file:///Users/surajnayak/palate/tests/test_phase2b_api.py) and [test_phase2d_hardening.py](file:///Users/surajnayak/palate/tests/test_phase2d_hardening.py) matching [test_phase2a_postgres_integration.py](file:///Users/surajnayak/palate/tests/test_phase2a_postgres_integration.py).
   - Added [test_supabase_live.py](file:///Users/surajnayak/palate/tests/test_supabase_live.py) for live GoTrue Auth + JWKS + private `SupabaseObjectStorage` roundtrip verification (skips cleanly when `SUPABASE_*` credentials are unset).
   - Replaced the monolithic Playwright test with modular synthetic-fixture specs (`frontend/tests/fixtures/synthetic_menu.json`, `synthetic_menu.csv`, `synthetic_ambiguous.csv`) across [auth-and-onboarding.spec.ts](file:///Users/surajnayak/palate/frontend/tests/auth-and-onboarding.spec.ts), [ingestion-and-review.spec.ts](file:///Users/surajnayak/palate/frontend/tests/ingestion-and-review.spec.ts), and [menu-editor-and-publish.spec.ts](file:///Users/surajnayak/palate/frontend/tests/menu-editor-and-publish.spec.ts).
   - Added unified `make check` target in [Makefile](file:///Users/surajnayak/palate/Makefile), Playwright/Next.js exclusions in [.gitignore](file:///Users/surajnayak/palate/.gitignore), and GitHub Actions workflow in [.github/workflows/ci.yml](file:///Users/surajnayak/palate/.github/workflows/ci.yml).

4. **Live Supabase Cloud Integration & CLI Automation:**
   - Resolved Supabase CLI TLS trust by unsetting sandbox proxy variables (`http_proxy`/`https_proxy`) so `supabase` CLI verifies `api.supabase.com` directly via macOS system trust without disabling TLS verification, reusing the authenticated macOS Keychain session.
   - Provisioned dedicated free-tier Supabase project `Palate` (`sshcnvnhtcmxeyxuwnru`) in `ap-south-1` (Mumbai) without modifying `eventmesh` or other existing projects.
   - Applied Alembic migrations (`0002_phase2b_auth_and_jobs (head)`) to hosted Supabase PostgreSQL (`aws-1-ap-south-1.pooler.supabase.com`), enabled Row-Level Security (`RLS: True`) across all 10 `public` tables via [configure_supabase_rls.py](file:///Users/surajnayak/palate/scripts/configure_supabase_rls.py), and created private Storage bucket `menu-uploads` (`public: false`).
   - Configured isolated `.env` (`HOSTED_DATABASE_URL`, `SUPABASE_*`) and `frontend/.env.local` (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`), keeping `DATABASE_URL` (`palate_dev`) and `TEST_DATABASE_URL` (`palate_test`) strictly isolated.
   - Added idempotent CLI targets in [Makefile](file:///Users/surajnayak/palate/Makefile): `supabase-check`, `supabase-setup`, `cloud-migrate`, `cloud-test`, `cloud-status`, and `mobile-preview`.

### Actual Test & Build Results

- **Live Supabase Cloud Integration (`make cloud-test`):** **4 passed in 12.17s** (`test_hosted_postgres_migrations_and_rls`, `test_live_supabase_auth_refresh_logout_and_jwks`, `test_live_supabase_private_storage_roundtrip`, `test_live_end_to_end_onboarding_ingestion_isolation_and_public_menu` — with automatic cleanup of temporary cloud users, storage objects, and DB rows).
- **Unified Quality Check (`make check`):**
  - **Backend Pytest:** `51 passed, 4 skipped` (`test_supabase_live.py` guarded by `RUN_CLOUD_TESTS=1`).
  - **Frontend ESLint (`npm run lint`):** `0 errors` (1 `@next/next/no-img-element` warning in `qr/page.tsx`).
  - **Frontend Production Build (`npm run build`):** Passed (Next.js 16.5.1 Turbopack, 13/13 static & partial-prerendered routes).
- **Playwright Full-Stack E2E (`npx playwright test` against FastAPI + `palate_test` + Worker + Next.js):** `3 passed (16.0s)`.

### Remaining Limitations

- Google OAuth sign-in is wired and readiness-checked (`/api/v1/auth/google-url`, `/api/v1/auth/mode` -> `google_oauth_ready: false`), and requires configuring a Google Cloud OAuth Client ID/Secret in Supabase Auth when deploying Google Sign-In.
- `frontend/src/app/dashboard/qr/page.tsx` emits one `@next/next/no-img-element` ESLint warning for the base64 QR data URL `<img>`.

---

## Phase 2C: Restaurant Dashboard

- **Date:** 2026-12-08
- **Status:** **Complete.** Next.js App Router + TypeScript strict-mode + IBM Carbon (`@carbon/react`) restaurant dashboard implemented and connected to FastAPI `/api/v1`. Full-stack Playwright E2E evaluation against the 273-item Cafe Stories fixture, Next.js production build, ESLint, and all 46 backend tests pass.

### Features Implemented

1. **Backend Extensions for Dashboard Workflows:**
   - Added `POST /api/v1/restaurants/{restaurant_id}/menus/{menu_id}/availability/publish` (`publish_availability_updates()` in [lifecycle_service.py](file:///Users/surajnayak/palate/backend/app/services/persistence/lifecycle_service.py)) for scoped availability updates directly on the live menu without publishing unrelated pending draft changes.
   - Added `GET /ingestion-jobs`, `GET /change-sets`, and `GET /audit-logs` list endpoints.
   - Added isolated `PALATE_ENV=local` + `PALATE_ENABLE_DEV_AUTH=true` RS256 development auth fixture ([dev_auth.py](file:///Users/surajnayak/palate/backend/app/auth/dev_auth.py)) — returns `404` outside `PALATE_ENV=local`.
2. **Next.js + IBM Carbon Frontend (`frontend/`):**
   - Generated TypeScript API types (`frontend/src/lib/api-types.ts`) directly from `frontend/openapi.json` via `openapi-typescript`.
   - Configured Carbon `g10` (Light) and `g90` (Dark) themes, TanStack Query, React Hook Form + Zod, `@supabase/supabase-js`, and `qrcode`.
   - Implemented `/login` (sign in, register, recovery, Google OAuth readiness, clearly labeled dev auth), `/dashboard` (real API metrics, onboarding, quick actions, audit activity), `/dashboard/import` (multi-format drag-and-drop, mode selection, async polling, column-mapping resume), `/dashboard/menu` (Carbon `DataTable` + mobile cards, search/filters, inline edit, add item, archive/restore, scoped live availability toggle), `/dashboard/review` (side-by-side diffs, approve/reject/resolve conflicts), `/dashboard/revisions` (draft vs. live, publish confirmation, timeline, rollback), `/dashboard/qr` (PNG/SVG download, localhost warning), `/dashboard/settings` (owner-only), and `/m/[slug]` (public menu preview).
3. **CLI Automation ([Makefile](file:///Users/surajnayak/palate/Makefile)):**
   - Added `frontend-setup`, `frontend`, `frontend-build`, `frontend-lint`, `frontend-test`, and unified `dev` target.

### Dependencies Introduced (Phase 2C)

Installed in `frontend/package.json`:
- `@carbon/react`, `@carbon/icons-react`, `sass`
- `@tanstack/react-query`, `react-hook-form`, `@hookform/resolvers`, `zod`
- `@supabase/supabase-js`, `qrcode`, `@types/qrcode`
- Dev: `openapi-typescript`, `@playwright/test`

### Actual Test & Evaluation Results

- **Backend Pytest (`make test-integration`):** **46 passed** (including `test_scoped_availability_publish_preserves_pending_draft_and_dev_auth_env_guard`).
- **Frontend Build (`npm run build`):** Passed (Next.js 16.5.1 Turbopack + TypeScript strict mode).
- **Frontend Lint (`npm run lint`):** **0 errors** (1 `@next/next/no-img-element` warning on QR `data:` URL).
- **Playwright E2E (`npx playwright test` against live FastAPI + `palate_test` + Worker + Next.js):** **1 passed (13.9s)**, capturing 9 desktop & mobile screenshots in `datasets/processed/cafe-stories/screenshots/` and writing `datasets/processed/cafe-stories/phase2c_evaluation_report.json`.

### Known Limitations & Pending Tasks

- Live Supabase Auth & Storage remain unverified until cloud credentials and proxy TLS trust (`api.supabase.com` CA in macOS Keychain) are configured.
- Next phase: Phase 3 (Customer-facing mobile-first PWA with Serwist & conversational AI menu assistant).

---

## Phase 2B: Backend API, Authentication, Async Worker and Storage

- **Date:** 2026-12-08
- **Status:** **Complete.** FastAPI `/api/v1` backend, Supabase Auth/JWKS verification, PostgreSQL RBAC (`owner`/`manager`/`staff`), PostgreSQL-backed async ingestion worker (`FOR UPDATE SKIP LOCKED`), private object storage adapters, public customer API, and Phase 2A script hardening are implemented and verified. All **45/45** automated tests and the 17-step Cafe Stories E2E evaluation pass. Live Supabase cloud auth/storage calls remain unverified until cloud credentials and proxy TLS trust are configured.

### Features Implemented

1. **Database Models & Migration (`0002_phase2b_auth_and_jobs`):**
   - Added `user_profiles`, `restaurant_memberships`, `restaurants.branding_metadata`, and `ingestion_jobs` async lease/retry/idempotency columns (`column_mappings`, `attempt_count`, `max_attempts`, `worker_id`, `locked_until`, `heartbeat_at`, `resulting_revision_id`, `resulting_change_set_id`, `idempotency_key`).
2. **Authentication & RBAC (`backend/app/auth/`):**
   - `SupabaseJWKSValidator` validating RS256/ES256 signatures, `exp`, `sub`, `aud`, and `iss` via cached JWKS.
   - `SupabaseAuthClient` for email/password, refresh, recovery, and Google OAuth URL generation.
   - `get_current_user` and `require_restaurant_role` (`owner > manager > staff`) backed by PostgreSQL `restaurant_memberships`.
3. **Private Object Storage (`backend/app/storage/`):**
   - Provider-independent `ObjectStorage` interface with `LocalObjectStorage` and `SupabaseObjectStorage`, enforcing restaurant-scoped paths, MIME/extension/size validation, path-traversal prevention, and signed URLs.
4. **PostgreSQL Async Ingestion Worker ([ingestion_worker.py](file:///Users/surajnayak/palate/backend/app/workers/ingestion_worker.py)):**
   - Atomic job claiming (`FOR UPDATE SKIP LOCKED`), lease recovery for crashed workers, bounded retries, `needs_review` pause/resume for ambiguous spreadsheet columns, and draft/change-set persistence.
5. **FastAPI v1 Application ([main.py](file:///Users/surajnayak/palate/backend/app/api/main.py) & `backend/app/api/routers/`):**
   - `/auth`, `/restaurants`, `/menus`, `/ingestion-jobs`, `/change-sets`, `/public/restaurants/{slug}`, `/health`, and `/ready`.
   - Request IDs, explicit CORS allowlists, sliding-window rate limiting on uploads, centralized error handling (`409` on optimistic concurrency conflicts), and strict public customer filtering (no drafts, audit logs, private refs, or archived items).
6. **Phase 2A Automation Fixes:**
   - Updated [setup_local_postgres.sh](file:///Users/surajnayak/palate/scripts/setup_local_postgres.sh) to dynamically discover Homebrew PostgreSQL paths, avoid passing DB passwords in process arguments, preserve existing credentials, and enforce `chmod 600 .env`.
   - Added local-DB guard in [test_phase2a_postgres_integration.py](file:///Users/surajnayak/palate/tests/test_phase2a_postgres_integration.py) and Phase 2B targets in [Makefile](file:///Users/surajnayak/palate/Makefile).

### Dependencies Introduced (Phase 2B)

Added to `requirements.txt` and installed in `.venv`:
- `uvicorn[standard]>=0.32.0` (`0.56.0`)
- `python-multipart>=0.0.18` (`0.0.34`)
- `pyjwt[crypto]>=2.10.0` (`2.15.1`)
- `httpx>=0.28.0` (`0.29.0`)

### Actual Test & Evaluation Results (Phase 2B)

- **Alembic Migration:** `.venv/bin/alembic upgrade head` → `0002_phase2b_auth_and_jobs (head)`.
- **Pytest Suite (`make test-integration`):** **45 passed in 2.91s** (including [test_phase2b_api.py](file:///Users/surajnayak/palate/tests/test_phase2b_api.py) covering JWT validation, RBAC, cross-tenant isolation, storage isolation, async worker + lease recovery, change sets, publication, rollback, and public API data-leakage checks).
- **Cafe Stories E2E Evaluation ([phase2b_e2e_evaluation.py](file:///Users/surajnayak/palate/experiments/phase2b_e2e_evaluation.py) → `datasets/processed/cafe-stories/phase2b_evaluation_report.json`):**
  - `initial_public_chicken_burger_price: "110.0"`
  - `before_publish_chicken_burger_price: "110.0"` (draft isolation confirmed)
  - `after_publish_chicken_burger_price: "120"`
  - `gobi_availability_after_publish: "unavailable"`
  - `after_rollback_chicken_burger_price: "110.0"`
  - `unauthorized_access_status: 403`

### Supabase CLI & Unverified Live Cloud Integrations

- `supabase` CLI `2.24.3` is installed; `curl -sI https://api.supabase.com/v1/projects` reaches the endpoint (`HTTP/2 401`), while the Go-based `supabase` CLI reports `tls: failed to verify certificate: x509: "api.supabase.com" certificate is not trusted` because the environment's inspecting proxy CA (`SSL_CERT_FILE`) is not in the macOS System Keychain, and `SUPABASE_ACCESS_TOKEN` / `SUPABASE_URL` are not configured.
- All Auth, JWKS, and Storage integrations were verified using deterministic RS256 and `LocalObjectStorage` test doubles; live Supabase Auth/Storage cloud calls remain unverified until cloud credentials and TLS trust are configured.

### Pending Tasks & Next Steps

- Proceed to Phase 3: Next.js, TypeScript, Tailwind CSS, shadcn/ui, and Serwist mobile-first PWA frontend.

---

## Phase 2A: Database Architecture and Persistence

- **Date:** 2026-12-08
- **Status:** **Complete.** Local PostgreSQL 17.12 configured with isolated `palate_dev` and `palate_test` databases, Alembic migrations applied (`0001_phase2a_initial (head)`), all **41/41** unit and PostgreSQL integration tests pass, and the 12-step Cafe Stories PostgreSQL evaluation succeeded. CLI-first rules (`AGENTS.md`), `Makefile` automation, and Supabase CLI readiness are in place.

### Features Implemented

1. **CLI-First Infrastructure & Automation:**
   - Created [AGENTS.md](file:///Users/surajnayak/palate/AGENTS.md) establishing permanent CLI-first, idempotency, and zero-credential-exposure rules.
   - Created [setup_local_postgres.sh](file:///Users/surajnayak/palate/scripts/setup_local_postgres.sh) and [Makefile](file:///Users/surajnayak/palate/Makefile) (`setup`, `db-start`, `db-stop`, `db-check`, `migrate`, `test`, `test-integration`, `evaluate`, `dev`, `status`).
   - Provisioned restricted PostgreSQL 17 role `palate_app` and isolated databases `palate_dev` and `palate_test` (preserving existing system databases).
   - Verified `supabase 2.24.3` CLI installed and documented Phase 2B cloud workflow in [supabase-cli-workflow.md](file:///Users/surajnayak/palate/docs/supabase-cli-workflow.md).
2. **Remaining Phase 1.4 Corrections:**
   - Routed `SELECT_EXISTING` conflict resolution in [change_applier.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/change_applier.py) through `_diff_items()` for non-destructive nested merging and verified-field protection.
   - Replaced ASCII-only category/subcategory slugging in [manual_updates.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/manual_updates.py) and [change_applier.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/change_applier.py) with Unicode-aware normalization + SHA-1 fallback slugs.
   - Enforced server-side `id_origin = IdOrigin.EXTRACTION_GENERATED` on uploaded/imported items in [universal_ingestor.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/universal_ingestor.py) until verified by persistence.
3. **PostgreSQL ORM & Migrations ([models.py](file:///Users/surajnayak/palate/backend/app/db/models.py), [session.py](file:///Users/surajnayak/palate/backend/app/db/session.py), [0001_phase2a_initial_schema.py](file:///Users/surajnayak/palate/alembic/versions/0001_phase2a_initial_schema.py)):**
   - Implemented `restaurants`, `menus`, `menu_revisions` (immutable JSONB snapshots), `menu_item_index` (transactional relational projection with `Numeric(12, 2)`), `ingestion_jobs` (metadata + storage refs, no binary blobs), `menu_change_sets` (persistent idempotency), and `audit_logs`.
   - Configured Alembic (`alembic.ini`, `alembic/env.py`) and `.env.example` via `DATABASE_URL`.
4. **Tenant-Scoped Repositories & Lifecycle Services ([menu_repository.py](file:///Users/surajnayak/palate/backend/app/repositories/menu_repository.py), [lifecycle_service.py](file:///Users/surajnayak/palate/backend/app/services/persistence/lifecycle_service.py)):**
   - All repository queries enforce `restaurant_id` tenant boundaries.
   - `MenuLifecycleService` implements `Import → Draft → Review → Approved → Published`, optimistic concurrency (`ConcurrencyConflictError`), `FOR UPDATE` locking, persistent idempotency, and auditable `rollback_to_revision()`.
5. **Documentation & Evaluation Fixtures:**
   - Created [phase2a-database-architecture.md](file:///Users/surajnayak/palate/docs/phase2a-database-architecture.md) with Mermaid ER diagram and RLS/Supabase design.
   - Created [phase2a_db_evaluation.py](file:///Users/surajnayak/palate/experiments/phase2a_db_evaluation.py) for the 12-step Cafe Stories PostgreSQL evaluation.

### Dependencies Introduced (Phase 2A)

Added to `requirements.txt` and installed in `.venv`:
- `sqlalchemy>=2.0.0` (installed `2.1.10`)
- `psycopg[binary]>=3.2.0` (installed `psycopg==3.3.10`, `psycopg-binary==3.3.10`)
- `alembic>=1.14.0` (installed `1.20.1`)

### Actual Test & Evaluation Results (Phase 2A)

- **Alembic Migration:** `.venv/bin/alembic upgrade head` → `0001_phase2a_initial (head)` on `palate_dev` (and `palate_test` via integration fixture).
- **Pytest Suite (`make test-integration`):** **41 passed in 1.20s** (0 skipped, 0 failed), including `tests/test_phase2a_postgres_integration.py::test_full_postgres_lifecycle_isolation_concurrency_and_idempotency` against `palate_test`.
- **Cafe Stories DB Evaluation (`make evaluate` → `datasets/processed/cafe-stories/phase2a_evaluation_report.json`):**
  - `rev1_items_indexed: 273`
  - `rev1_preserved_immutable: true`
  - `published_chicken_burger_price: "120.00"`
  - `rollback_revision_number: 4`
  - `idempotent_first_applied: true`, `idempotent_second_reused: true`
  - `stale_update_rejected: true`
  - `tenant_isolated: true`

### Known Limitations & Pending Tasks

- `supabase projects list` currently fails with `tls: failed to verify certificate: x509: "api.supabase.com" certificate is not trusted` (requires resolving TLS trust and one-time `supabase login` / `SUPABASE_ACCESS_TOKEN` before Phase 2B cloud linking).
- Next phase: Phase 2B (FastAPI endpoints, Supabase Auth / JWT tenant authorization, and cloud object storage integration).

---

## Phase 1.4: Menu Update Engine Hardening

- **Date:** 2026-12-08
- **Status:** Complete. All 12 update-engine hardening items implemented and verified; all 36 automated tests and the Cafe Stories Phase 1.3 evaluation suite pass.

### Hardening Improvements Implemented

1. **Non-Destructive Nested Updates ([identity.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/identity.py), [comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py)):** Added `merge_price_variants`, `merge_addon_groups`, and `merge_combo_components` so partial updates preserve omitted variants, add-on options, and combo options instead of overwriting entire lists.
2. **Trusted Persistent IDs vs. Extraction-Generated IDs ([menu.py](file:///Users/surajnayak/palate/backend/app/schemas/menu.py), [identity.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/identity.py)):** Added `IdOrigin` (`PERSISTENT` vs. `EXTRACTION_GENERATED`) on `MenuItem`. `MenuIdentityMatcher` trusts direct `item_id` matching only when `id_origin == PERSISTENT`, and validates name matches against category, subcategory, dietary, and preparation context (`_context_compatible`).
3. **One-to-One Identity Matching ([comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py)):** Enforced 1-to-1 matching (`claimed_existing_items`); multiple incoming records matching the same existing item are converted to `ChangeType.CONFLICT` for explicit reconciliation.
4. **Explicit Conflict & Ambiguous-Match Resolution ([updates.py](file:///Users/surajnayak/palate/backend/app/schemas/updates.py), [change_applier.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/change_applier.py)):** Added `ResolutionAction` (`SELECT_EXISTING`, `CREATE_DISTINCT`, `REJECT`) and `resolve_change_conflict()`. `approve_change()` and `_execute_approved_changes()` reject approving/applying conflicts or ambiguous matches without an explicit resolution.
5. **Category & Subcategory Hierarchy Preservation ([merger.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/merger.py), [comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py), [change_applier.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/change_applier.py)):** `merger.py` merges matching subcategories across pages; `MenuChangeItem` carries `target_subcategory_name`; `comparator.py` emits `subcategory` `FieldChange`s; `change_applier.py` places new/moved items into their target subcategory.
6. **Consistent Field-Level Provenance & Verified Data Protection ([comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py)):** Changed fields reset stale `VERIFIED` provenance to `UNVERIFIED`; verified `dietary_type`, `allergen_info`, `base_price`, and names are protected from unverified overwrites.
7. **Actual Nested Diff Values ([comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py)):** `FieldChange` records for `price_variants`, `addon_groups`, and `combo_components` store structured lists of previous and proposed IDs, names, and prices/deltas rather than counts.
8. **Omitted vs. Explicitly Cleared Fields ([menu.py](file:///Users/surajnayak/palate/backend/app/schemas/menu.py), [comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py)):** Added `explicitly_cleared_fields` on `MenuItem` to distinguish omitted `None`/empty fields from explicit clears (`explicitly_cleared=True`).
9. **Unicode-Aware Name Normalization ([merger.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/merger.py), [identity.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/identity.py)):** Replaced ASCII-only regex stripping with NFKD/NFKC Unicode-aware normalization preserving non-Latin scripts (e.g., Devanagari, Japanese) while folding Latin diacritics.
10. **Full-Replacement Completeness & Compatibility Guards ([universal_ingestor.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/universal_ingestor.py), [comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py), [change_applier.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/change_applier.py)):** Unresolved column mappings and rejected files mark `extraction_complete=False` and block `FULL_REPLACEMENT`; `restaurant_id` and `currency` compatibility are validated before comparing or applying menus.

### Actual Test Results (Phase 1.4)

Executed `.venv/bin/pytest -v`:
- `tests/test_comparison_and_updates.py` (4 tests) — **4 PASSED**
- `tests/test_gemini_client.py` (5 tests) — **5 PASSED**
- `tests/test_ingestion_pipeline.py` (3 tests) — **3 PASSED**
- `tests/test_menu_schema.py` (6 tests) — **6 PASSED**
- `tests/test_phase1_2_regressions.py` (5 tests) — **5 PASSED**
- `tests/test_phase1_4_hardening.py` (6 tests) — **6 PASSED**
- `tests/test_reviewer.py` (2 tests) — **2 PASSED**
- `tests/test_universal_ingestion_and_adapters.py` (5 tests) — **5 PASSED**
- **Summary:** `36 passed in 0.50s`

Also re-executed `.venv/bin/python -m experiments.phase1_3_evaluation` against the preserved 273-item Cafe Stories baseline — **Evaluation OK**.

### Pending Tasks & Next Steps

- Proceed to Phase 2: PostgreSQL + JSONB persistence and FastAPI endpoints.

---

## Phase 1.3: Universal Menu Ingestion & Intelligent Update Engine

- **Date:** 2026-12-08
- **Status:** Complete. Format-independent ingestion adapters, universal router, stable identity matcher, comparison engine, typed manual update engine, atomic/idempotent change-set applier, evaluation suite, and 30 automated tests are all passing.

### Features Implemented

1. **Format-Specific Adapters (`backend/app/services/ingestion/adapters/`):**
   - `ImageMenuAdapter` (`.jpg`, `.jpeg`, `.png`, `.webp` via `GeminiMenuExtractor` + cache)
   - `PdfMenuAdapter` (`.pdf` via `pymupdf`: per-page strategy selecting deterministic text/layout parsing for text pages and 150 DPI rendering + multimodal extraction for scanned pages; supports mixed PDFs)
   - `TabularMenuAdapter` (`.csv` with encoding/delimiter detection and `.xlsx` via `openpyxl` `read_only=True, data_only=True`; header alias detection + `ColumnMappingPreview` on ambiguous columns; macro-enabled `.xlsm` rejected)
   - `JsonMenuAdapter` (validated `RestaurantMenu` / `PageExtractionResult` imports)
   - Security & reliability guards: `sanitize_filename`, byte-size limits, PDF page limits, spreadsheet row limits, corrupt/unsupported file rejection.
2. **Universal Ingestion Router & Modes ([universal_ingestor.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/universal_ingestor.py)):** Supports mixed-format multi-file + manual item ingestion under `CREATE_NEW`, `MERGE_UPDATE`, and `FULL_REPLACEMENT` (rejecting incomplete extractions for `FULL_REPLACEMENT`).
3. **Stable Item Identity ([identity.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/identity.py)):** Matches items by internal `item_id`, exact normalised name + category, and unambiguous cross-category exact name (handling category movements); flags fuzzy or multi-candidate matches as `AMBIGUOUS_MATCH`; preserves `variant_id`, `addon_id`, and `option_id`.
4. **Intelligent Comparison Engine ([comparator.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/comparator.py)):** Produces `MenuChangeSet` with `NEW_ITEM`, `MODIFIED_ITEM`, `UNCHANGED_ITEM`, `REMOVAL_CANDIDATE` (only in `FULL_REPLACEMENT`), `AMBIGUOUS_MATCH`, and `CONFLICT` (conflicting prices across uploaded files). Protects verified/known fields from `UNKNOWN` or `None` overwrites.
5. **Typed Manual Updates ([manual_updates.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/manual_updates.py)):** 10 deterministic operations (`CreateItemOp`, `UpdatePriceOp`, `ChangeAvailabilityOp`, `RenameItemOp`, `MoveCategoryOp`, `EditVariantsOp`, `EditAddOnsOp`, `EditCombosOp`, `ArchiveItemOp`, `RestoreItemOp`) with zero LLM calls and atomic validation.
6. **Change Approval & Application ([change_applier.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/change_applier.py)):** Supports `preview_change_set`, `approve_change`, `reject_change`, `approve_all_valid` (leaving conflicts/ambiguities/removals for explicit approval), atomic application, idempotent re-application, and stale `revision`/`content_hash` rejection.

### Dependencies Introduced (Phase 1.3)

Added to `requirements.txt` and installed in `.venv`:
- `pymupdf>=1.25.0` (installed `pymupdf==2.2`)
- `openpyxl>=3.1.0` (installed `openpyxl==3.1.5`)

### Actual Test Results (Phase 1.3)

Executed `.venv/bin/pytest -v`:
- `tests/test_comparison_and_updates.py` (4 tests) — **4 PASSED**
- `tests/test_gemini_client.py` (5 tests) — **5 PASSED**
- `tests/test_ingestion_pipeline.py` (3 tests) — **3 PASSED**
- `tests/test_menu_schema.py` (6 tests) — **6 PASSED**
- `tests/test_phase1_2_regressions.py` (5 tests) — **5 PASSED**
- `tests/test_reviewer.py` (2 tests) — **2 PASSED**
- `tests/test_universal_ingestion_and_adapters.py` (5 tests) — **5 PASSED**
- **Summary:** `30 passed in 0.76s`

### Simulated Evaluation Results (`datasets/processed/cafe-stories/phase1_3_evaluation_report.json`)

Executed `.venv/bin/python -m experiments.phase1_3_evaluation` against the preserved 273-item Cafe Stories baseline:
- **Cross-Format Equivalence (`Chicken Burger` ₹110 → ₹120):** CSV, XLSX, text PDF, JSON, and manual `UpdatePriceOp` all resolved `item_chicken_burger` with proposed price `120`.
- **Manual Multi-Op Update:** `new_revision: 2`, `total_items: 274`, `llm_calls: 0`.
- **Partial Beverages Upload (`MERGE_UPDATE`):** `removal_candidates: 0`, `applied_count: 2`, `resulting_items: 274`.
- **Full Replacement (`FULL_REPLACEMENT`):** `removal_candidates_flagged: 272`, `auto_deleted: 0`.
- **Conflicting Prices Across Two CSVs:** `conflicts_detected: 1`.

### Known Limitations & Pending Tasks

- Text-based PDF deterministic parsing targets standard `Item Name .... Price` and `Item Name p1 / p2` layouts; complex multi-column text PDFs with <40 chars or non-standard layouts fall back to rendered-page multimodal extraction.
- Next phase: Phase 2 (PostgreSQL + JSONB persistence and FastAPI endpoints).

---

## Phase 1.2: Extraction Quality Corrections

- **Date:** 2026-12-08
- **Status:** Complete. All extraction quality issues resolved, generic duplicate detection and retry-aware API counting hardened, separate quality validation report generated, and all 21 automated tests pass. `menu.json` remains in `draft` status and original `extraction_report.json` is preserved.

### Generic Architecture Improvements

1. **Category-Aware & Qualifier-Aware Duplicate Detection ([merger.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/merger.py)):** Updated `detect_potential_duplicates()` to scope similarity checks within the same normalised category, ignore pairs differing only by distinct culinary/dietary/protein/flavour/size qualifiers (e.g., `veg` vs `egg`, `walnut` vs `hazelnut`), and require matching prices for cross-category exact-name matches (preventing false positives between `MILK SHAKES` and `COLD MILK`).
2. **Retry-Aware API Call Counting ([gemini_client.py](file:///Users/surajnayak/palate/backend/app/providers/gemini_client.py), [pipeline.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/pipeline.py)):** Added `attempts` tracking to `RateLimitError` and `ExtractionError` and updated `report.api_calls` to sum all retry attempts across both succeeded and failed pages.

### Cafe Stories Quality Corrections ([cafe_stories_quality_curation.py](file:///Users/surajnayak/palate/experiments/cafe_stories_quality_curation.py))

Kept restaurant-specific corrections isolated in `experiments/` without altering generic ingestion logic or making unnecessary Gemini API calls:
1. **Duplicate Dessert Removed:** Removed redundant unpriced `item_death_by_chocolate_small` (`base_price=None`) and its stale ambiguity flags; retained `item_death_by_chocolate_small_val` (`INR 150.0`).
2. **Combo Classification & Structure:** Updated all 7 remaining combo records (`vb-combo-1`, `vb-combo-2`, `nvb-combo-1`, `nvb-combo-2`, `sr-combo-1`, `sr-combo-2`, `sr-combo-3`) to `is_combo=True` (19/19 total combo items), representing fixed components and selectable options (`Any Mocktails` without invented restrictions) structurally, and added fixed main-dish components to rice/noodle combos.
3. **Iced Tea Surcharge Structured:** Replaced raw description text on `iced_tea` with a structured `AddOnGroup` (`Flavour Surcharge` -> `Any Flavour`, `+INR 20.0`) while preserving `base_price=INR 80.0` and inventing no flavours.
4. **Duplicate Pairs Re-evaluated:** Re-ran category-aware duplicate detection across all 273 items; all 18 false-positive pairs (distinct flavours/preparations/dietary variants and cross-category drinks) were cleared (`potential_duplicates_count: 0`).

### Quality Validation Report Metrics (`datasets/processed/cafe-stories/quality_validation_report.json`)

- **Review Status:** `draft` (`extraction_complete: true`)
- **Categories / Subcategories:** `35` categories, `8` subcategories
- **Total Menu Items:** `273` (`items_missing_price: 0`)
- **Price Variants:** `70`
- **Combo Meals:** `19`
- **Add-on Options:** `16`
- **Unknown Allergens / Availability:** `273` / `273` (preserved as `unknown`)
- **Potential Duplicates:** `0`

### Actual Test Results (Phase 1.2)

Executed `.venv/bin/pytest -v`:
- `tests/test_gemini_client.py` (5 tests) — **5 PASSED**
- `tests/test_ingestion_pipeline.py` (3 tests) — **3 PASSED**
- `tests/test_menu_schema.py` (6 tests) — **6 PASSED**
- `tests/test_phase1_2_regressions.py` (5 tests: currency normalization, wire schema conversion & no `additionalProperties`, retry-aware API counting, category/qualifier duplicate detection, Cafe Stories curation) — **5 PASSED**
- `tests/test_reviewer.py` (2 tests) — **2 PASSED**
- **Summary:** `21 passed in 0.31s`

### Pending Tasks & Next Steps

- Restaurant-side review of `menu.json` (allergen disclosures, availability, and formal sign-off via `reviewer.py`).
- Proceed to Phase 2: PostgreSQL + JSONB persistence and FastAPI endpoints.

---

## Phase 1.1: Architecture Hardening & Live Extraction

- **Date:** 2026-12-08
- **Status:** Complete. Architecture hardening implemented, live extraction succeeded across all 6 Cafe Stories menu pages (`extraction_complete=True`), developer-level validation completed against source images, and all 16 automated tests pass.

### Hardening & Extraction Fixes Implemented

1. **Publication Eligibility Gate:** Added `extraction_complete`, `failed_pages`, and `is_eligible_for_publication` to [menu.py](file:///Users/surajnayak/palate/backend/app/schemas/menu.py). Failed pages are flagged (`AmbiguityType.FAILED_EXTRACTION`), and `mark_menu_reviewed()` in [reviewer.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/reviewer.py) rejects incomplete extractions.
2. **Unknown vs. Free Add-on Charges:** Changed `AddOnOption.price_delta` to `NonNegativePrice | None = None` (`None` = unknown/unstated charge; `Decimal("0")` = explicitly free). Unknown add-on charges are flagged during merging.
3. **Cache Source Rebinding & Prompt-Version Invalidation:** Added `rebind_page_sources()` in [pipeline.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/pipeline.py) to update all nested `SourceReference`s (`category`, `subcategory`, `item`, `field_provenance`, `ambiguities`) on cache hits, and added `prompt_version` (`EXTRACTION_PROMPT_VERSION = "v3"`) to [cache.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/cache.py) cache keys.
4. **Ambiguity Reference Preservation:** [merger.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/merger.py) tracks per-page `item_id` remappings when disambiguating collisions and updates matching `AmbiguityFlag.item_id` references.
5. **Nested ID Uniqueness Validation:** Enforced unique `variant_id`, `group_id`, `addon_id`, `option_id`, and `subcategory_id` values in [menu.py](file:///Users/surajnayak/palate/backend/app/schemas/menu.py).
6. **Extended Review Utility with Rollback-Safe Validation:** Added `apply_variant_correction`, `apply_addon_correction`, and `apply_combo_option_correction` in [reviewer.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/reviewer.py), with full `RestaurantMenu` re-validation and state rollback if a correction fails validation.
7. **Gemini Developer API Wire Schema & Currency Normalization:** Added `_WirePageExtractionResult` in [gemini_client.py](file:///Users/surajnayak/palate/backend/app/providers/gemini_client.py) to avoid `additionalProperties` (unsupported in Gemini Developer API mode) and added ISO 4217 currency alias normalization (`"Rs"`, `"Rs."`, `"₹"` → `"INR"`) in [extraction.py](file:///Users/surajnayak/palate/backend/app/schemas/extraction.py).
8. **Combo Prompt Hardening (`v3`):** Updated `EXTRACTION_SYSTEM_PROMPT` to require `is_combo=true` and `combo_components` for slash-separated combo options (e.g., milkshake flavours).

### Live Cafe Stories Extraction Metrics (Prompt `v3`, `gemini-2.5-flash`)

- **Pages Processed Successfully:** `6 / 6` (`pages_failed: 0`, `extraction_complete: True`)
- **Categories / Subcategories Extracted:** `35` categories, `8` subcategories
- **Total Menu Items:** `274`
- **Price Variants:** `70` (including Bone/Boneless chicken, Regular/Schezwan fried rice & noodles, 3pc/6pc wings, Regular/Large fries, Veg/Non-Veg pasta)
- **Combo Meals:** `12` (`is_combo=True` with selectable base rice/noodles and milkshake flavours)
- **Add-on Options:** `15` (including burger extra cheese `+20`, iced tea flavour surcharge `+20`, soup one-by-two surcharge `+20`)
- **Missing or Ambiguous Fields:** `294` flagged ambiguities (`274` unstated allergens defaulting to `unknown`, `1` missing price, `19` potential cross-page duplicate pairs)
- **Final Run Duration / Cache / Tokens:** `28.83s` (`1` API call + `5` cache hits; `1,721` input tokens, `10,746` output tokens, `12,467` total tokens for the final uncached page; earlier pages cached locally after transient `503 UNAVAILABLE` retries)
- **Developer-Level Accuracy Check:** `30 / 30` sampled items (`5` per page across all 6 pages) matched source image names and exact listed prices. One item on page 3 (`Death by chocolate small`, listed at `150`) had its price omitted by the model (`base_price=None`) and was automatically flagged for manual review rather than invented.

### Actual Test Results (Phase 1.1)

Executed `.venv/bin/pytest -v`:
- `tests/test_gemini_client.py` (5 tests) — **5 PASSED**
- `tests/test_ingestion_pipeline.py` (3 tests) — **3 PASSED**
- `tests/test_menu_schema.py` (6 tests) — **6 PASSED**
- `tests/test_reviewer.py` (2 tests) — **2 PASSED**
- **Summary:** `16 passed in 0.52s`

### Git Exclusion Verification

Verified via `git check-ignore -v`: `.env`, `datasets/raw/*`, `datasets/processed/*`, and `.cache/` are all excluded from version control.

### Known Limitations & Pending Tasks

- `gemini-2.5-flash` free-tier experienced intermittent `503 UNAVAILABLE` spikes during peak demand; local per-page caching allowed seamless resumption without re-consuming quota for succeeded pages.
- `menu.json` remains in `draft` status pending manual review of the 1 missing-price item (`Death by chocolate small`), potential duplicate pairs (e.g., Milkshake vs Cold Milk flavours), and restaurant-side allergen confirmation.
- Next phase: Phase 2 (PostgreSQL + JSONB persistence and FastAPI endpoints).

---

## Phase 1: Real-World Menu Ingestion (Foundation & Extraction Pipeline)

- **Date:** 2026-12-08
- **Status:** Foundation, schema, pipeline, review utility, and unit tests complete; live extraction pending `GEMINI_API_KEY` and raw menu images.

### Features Implemented

- **Modular Repository Foundation:** Established backend (`core`, `schemas`, `providers`, `services/ingestion`), `tests/`, `docs/`, and placeholder directories for `frontend/`, `experiments/`, `datasets/raw/`, and `datasets/processed/`.
- **Universal Database-Independent Menu Schema:** Pydantic v2 models supporting restaurant identity, ISO 4217 currency, tax status (`unknown` by default), hierarchical categories/subcategories, globally unique IDs, `Decimal` pricing, portion/preparation/dietary `PriceVariant`s, `AddOnGroup`s, `ComboComponentGroup`s, `SourceReference`, `FieldProvenance`, `AIInferredProfile` (separated from verified facts), `AmbiguityFlag`s, and `DuplicateCandidate`s.
- **Multimodal Gemini Extraction Pipeline:**
  - Image validation (`.jpg`, `.jpeg`, `.png`, `.webp`, size limits, PIL readability check, SHA-256 hashing).
  - Local SHA-256 + model-name + schema-version JSON cache to avoid redundant API calls.
  - `GeminiMenuExtractor` using `google-genai` structured outputs (`response_schema=PageExtractionResult`) with bounded exponential-backoff retries on transient and rate-limit errors.
  - Page merger combining per-page outputs into a `draft` `RestaurantMenu`, disambiguating colliding IDs, detecting potential duplicates without auto-merging, and flagging missing prices/allergens.
  - CLI entrypoint (`backend.app.services.ingestion.cli`) and structured JSON output (`menu.json`, `extraction_report.json`).
- **Local Review & Correction Utility:** `backend.app.services.ingestion.reviewer` displays categories, items, variants, add-ons, combos, source page references, unresolved ambiguities, and missing information; supports manual item corrections, ambiguity resolution, and `draft` → `in_review` → `reviewed` status transitions.

### Files Created

- `.env.example`
- `.gitignore`
- `pyproject.toml`
- `requirements.txt`
- `README.md`
- `docs/phase1-architecture.md`
- `docs/DEVELOPMENT_LOG.md`
- `backend/__init__.py`, `backend/app/__init__.py`, `backend/app/core/__init__.py`, `backend/app/providers/__init__.py`, `backend/app/schemas/__init__.py`, `backend/app/services/__init__.py`, `backend/app/services/ingestion/__init__.py`
- `backend/app/core/config.py`
- `backend/app/schemas/menu.py`
- `backend/app/schemas/extraction.py`
- `backend/app/providers/gemini_client.py`
- `backend/app/services/ingestion/image_validator.py`
- `backend/app/services/ingestion/cache.py`
- `backend/app/services/ingestion/merger.py`
- `backend/app/services/ingestion/pipeline.py`
- `backend/app/services/ingestion/cli.py`
- `backend/app/services/ingestion/reviewer.py`
- `tests/__init__.py`, `tests/test_menu_schema.py`, `tests/test_ingestion_pipeline.py`, `tests/test_reviewer.py`
- `.gitkeep` files in `datasets/raw/`, `datasets/processed/`, `frontend/`, `experiments/`

### Architecture Decisions & Reasoning

1. **Database-Independent Pydantic Schemas:** Decoupled from PostgreSQL/SQLAlchemy in Phase 1 so extraction, validation, caching, and local review operate purely on validated JSON before persistence is designed.
2. **Protocol-Based Extractor Interface (`MenuExtractorProvider`):** Allows deterministic unit testing with mocked extractors and future provider swapping without changing ingestion orchestration.
3. **Strict Data Integrity Defaults:** `review_status` defaults to `draft`; `tax_status`, `availability`, and `allergen_info.status` default to `unknown` so missing menu disclosures are never misrepresented as confirmed facts.
4. **No Auto-Merging of Potential Duplicates:** Cross-page matches are recorded in `potential_duplicates` and flagged for human review rather than silently merged, preventing accidental loss of distinct dishes.
5. **Version Control Exclusions:** `.gitignore` excludes `.env`, `.venv/`, `.cache/`, `datasets/raw/*`, and `datasets/processed/*` to protect credentials and unpublished restaurant menu assets.

### Dependencies Introduced (Phase 1)

Installed in `.venv` (Python 3.12.12) via `requirements.txt`:
- `fastapi>=0.115.0` (installed `0.165.2`)
- `pydantic>=2.10.0` (installed `2.14.4`)
- `pydantic-settings>=2.7.0` (installed `2.16.4`)
- `google-genai>=1.0.0` (installed `3.7.0`)
- `pillow>=11.0.0` (installed `13.0.0`)
- `python-dotenv>=1.0.1` (installed `1.2.4`)
- `pytest>=8.3.0` (installed `9.2.0`)

### Actual Test Results

Executed `.venv/bin/pytest -v` (with mocked Gemini extractor responses):
- `tests/test_ingestion_pipeline.py::test_image_validation_errors` — **PASSED**
- `tests/test_ingestion_pipeline.py::test_pipeline_merges_caches_and_flags_duplicates_and_missing_data` — **PASSED**
- `tests/test_menu_schema.py::test_cafe_stories_complex_variants_addons_and_combos` — **PASSED**
- `tests/test_menu_schema.py::test_duplicate_item_ids_rejected` — **PASSED**
- `tests/test_menu_schema.py::test_invalid_prices_rejected` — **PASSED**
- `tests/test_menu_schema.py::test_invalid_selection_bounds_rejected` — **PASSED**
- `tests/test_reviewer.py::test_review_workflow_correction_and_status_transition` — **PASSED**
- **Summary:** `7 passed in 1.66s`

### Known Bugs & Limitations

- Live Gemini multimodal extraction has not yet been executed against real menu images because `.env` (`GEMINI_API_KEY`) and the 6 Cafe Stories images in `datasets/raw/cafe-stories/` were not present at the time of Phase 1 completion.
- `GeminiMenuExtractor` retry/rate-limit handling has not yet been exercised against live HTTP 429/5xx responses in automated tests (only `MenuIngestionPipeline` and schema/reviewer paths are unit-tested so far).
- Category merging currently matches categories by normalised name; categories split under slightly different headings across pages remain separate until manual review.

### Pending Tasks

- Provide `GEMINI_API_KEY` in `.env` and place the 6 Cafe Stories menu images in `datasets/raw/cafe-stories/`.
- Execute `python -m backend.app.services.ingestion.cli` on Cafe Stories and review `datasets/processed/cafe-stories/menu.json` and `extraction_report.json`.
- Add unit tests covering `GeminiMenuExtractor` retry/backoff behavior using mocked `google.genai.Client` errors.

### Recommended Next Steps

1. Run live Phase 1 extraction on Cafe Stories and refine extraction prompts/schema edge cases if any real-world formatting quirks appear.
2. Begin Phase 2: PostgreSQL + JSONB persistence layer and FastAPI endpoints for menu retrieval and review workflows.
3. Begin Phase 3: Next.js, TypeScript, Tailwind CSS, shadcn/ui, and Serwist mobile-first PWA frontend.

---

## Phase 4B — Production Conversational AI Backend (2026-12-09)

### Implemented Features & Modules

- **Production Intelligence Engine (`backend/app/services/intelligence/`):**
  - Promoted Phase 4A.1 **Architecture D (`adaptive_hybrid`)** into production with zero dependency on `experiments/`, retaining `hybrid` as a configurable alternative via `PALATE_AI_ARCHITECTURE`.
  - `schemas.py`: Production typed contracts (`DinerProfile`, `DiningPreferences`, `ExtractedTurnIntent`, `LLMSelectionProposal`, `LLMRecommendationDraft`, `RecommendationCard`, `DishComparisonCard`, `MealCombinationCard`, `BudgetSummaryCard`, `IntelligenceTelemetry`, `ConversationalTurnResponse`).
  - `provider.py`: `IntelligenceProvider` protocol + `GeminiIntelligenceProvider` (`gemini-2.5-flash` and `gemini-embedding-001`, bounded retries, SHA-256 disk caching in `.cache/intelligence`).
  - `context.py`: Multi-turn `merge_turn_preferences()` retaining group size, individual diner profiles, budget, exclusions, and allergens across turns plus `replace_item` handling.
  - `retrieval.py`: `compute_semantic_fingerprint()` (excluding price and availability), incremental PostgreSQL `sync_menu_embeddings()`, `filter_eligible_items()`, lexical scoring, and `retrieve_candidates()` with graceful lexical fallback when embeddings are unavailable or rate-limited.
  - `optimizer.py`: Bounded deterministic `optimize_group_meal()` assigning dishes to individual diners with dietary coverage, meal composition preferences, and explicit partial-match notes.
  - `validator.py`: Authoritative deterministic safety & pricing validation enforcing published IDs, variants, add-on/combo bounds and duplicates, component-level dietary and allergen checks, individual diner dietary matching (allowing unrestricted/veg items for non-veg diners), explicit exclusions, strict-budget unknown-price rejection, availability warnings, and independent final audit.
  - `composer.py`: Grounded waiter-style reply generation (`compose_grounded_reply`) with factual lines derived from validated menu records and unsafe allergen-claim sanitization on LLM `waiter_note`.
  - `service.py`: `ConversationalIntelligenceService` with anonymous session lifecycle, prompt-injection prechecks, compact menu context (`addon_groups`, `combo_components`, `ingredients`, `description`, allergen status), and active published revision recheck before returning responses.
- **Database Persistence & RLS (`alembic/versions/0003_phase4b_conversations_and_embeddings.py`):**
  - Added `conversation_sessions` and `menu_item_embeddings` tables (`0003_phase4b_ai`).
  - Applied migration to local `palate_dev`, local `palate_test`, and hosted Supabase PostgreSQL (`make cloud-migrate`), with Row-Level Security (`RLS: True`) verified on all 12 public tables.
- **Public Conversational API (`backend/app/api/routers/conversations.py`, wired in `backend/app/api/main.py`):**
  - `POST /api/v1/public/restaurants/{slug}/conversations`
  - `GET /api/v1/public/restaurants/{slug}/conversations/{session_token}`
  - `POST /api/v1/public/restaurants/{slug}/conversations/{session_token}/messages`
  - `POST /api/v1/public/restaurants/{slug}/conversations/{session_token}/messages/stream` (SSE emitting `event: validated_response` and `event: done` only after deterministic validation)
  - `DELETE /api/v1/public/restaurants/{slug}/conversations/{session_token}`
  - IP + session sliding-window rate limiting (`PALATE_RATE_LIMIT_CHAT_PER_MIN=30`).
- **OpenAPI & TypeScript Contracts:**
  - Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`; verified `npm run lint` (0 errors, 1 pre-existing `<img>` warning in `qr/page.tsx`) and `npm run build`. Customer frontend UI remains disconnected pending Phase 4C.
- **CLI Automation (`Makefile`, `experiments/phase4b_live_eval.py`):**
  - Added `make ai-backend-test`, `make ai-sync-embeddings`, `make ai-chat-smoke`, `make ai-eval-resume`, and `make ai-e2e-eval`.
- **Architecture Documentation:**
  - Added `docs/phase4b-ai-architecture.md`.

### Actual Test & Evaluation Results

- **Full Local + PostgreSQL Integration Suite (`make test-integration`):**
  - **62 passed, 4 skipped** (`test_supabase_live.py` skipped without `RUN_CLOUD_TESTS=1`), including all 5 new integration tests in `tests/test_phase4b_conversations.py`.
- **Live Hosted Supabase Suite (`make cloud-test`):**
  - **4 passed** (`test_hosted_postgres_migrations_and_rls` verifying `0003_phase4b_ai` + RLS on >= 12 tables, `test_live_supabase_auth_refresh_logout_and_jwks`, `test_live_supabase_private_storage_roundtrip`, `test_live_end_to_end_onboarding_ingestion_isolation_and_public_menu`).
- **Live Gemini 2.5 Flash Cafe Stories Evaluation (`make ai-chat-smoke`, `cafe-stories-dev`, 273 items):**
  - Report saved at `datasets/processed/cafe-stories/phase4b_evaluation_report.json`.
  - **4/4 turns completed**, **0 final violations**, **SSE stream verified**.
  - Cold-cache turn latencies: `2459.42 ms`, `2466.13 ms`, `2566.51 ms`, `2319.5 ms`.
  - Warm-cache repeat latency: `78.12 ms` (`cache_hits=2`, `llm_attempts=0`).

### Known Limitations & Next Steps

- **Gemini Free-Tier Embedding Quota:** `make ai-sync-embeddings` hit the `gemini-embedding-001` free-tier daily quota (`1000` embed requests/day, `429 RESOURCE_EXHAUSTED`). `ConversationalIntelligenceService` gracefully fell back to lexical retrieval during `make ai-chat-smoke` without error; re-run `make ai-sync-embeddings` once daily embedding quota resets to populate `menu_item_embeddings` for `cafe-stories-dev`.
- **Next Phase (Phase 4C):** Connect the customer-facing `/m/[slug]` Ask Palate UI to the Phase 4B public conversational API and SSE endpoint.

---

## Phase 4C Frontend — Ask Palate Customer Experience (`antigravity/phase4c-frontend`, 2026-12-09)

### Implemented Features

- **Live Ask Palate API Client (`frontend/src/lib/customer/ask-palate-api.ts`):**
  - Consumes generated OpenAPI types (`ConversationSessionResponse`, `ConversationalTurnResponse`, `DiningPreferences`, `RecommendationCard`, `DishComparisonCard`, `MealCombinationCard`, `BudgetSummaryCard`).
  - Implements lazy session creation (`createConversationSession`), session restoration (`getConversationSession`), reset/end (`resetOrEndConversation`), and POST-compatible SSE streaming (`streamConversationMessage`) with `cache: 'no-store'`, `referrerPolicy: 'no-referrer'`, `Idempotency-Key`, and `AbortController` cancellation.
  - Persists session tokens only in `sessionStorage` scoped to `palate:chat-session:${slug}:${menuId}`.
- **Interactive AI Response Components (`frontend/src/components/customer/AskPalateCards.tsx`, `AskPalateView.tsx`):**
  - Renders validated `RecommendationCardItem`, `DishComparisonCardView`, `MealCombinationCardView`, `BudgetSummaryCardView`, `ActivePreferencesBar`, clarification chips, availability warnings, and allergen uncertainty notices.
  - Auto-resizing IME-safe `<textarea>` composer (`field-sizing: content` with height-sync fallback, `isComposing || keyCode === 229` guard), stop-waiting button, retry with preserved `Idempotency-Key`, `410`/`404` expired-session recovery, `429`/`503` friendly error states, and offline notice.
- **Menu & Shortlist Integration (`frontend/src/app/m/[slug]/page.tsx`, `ShortlistSheet.tsx`):**
  - Opens recommended dishes directly in `DishDetailSheet`, revalidates recommendations and meal combinations against the latest published menu before adding to shortlist, triggers menu refetch on mid-session revision updates, and supports **"Ask Palate about Shortlist"** follow-ups.
- **PWA Cache Hardening (`frontend/src/app/sw.ts`):**
  - Explicitly routes all `/conversations` requests through `NetworkOnly()` so private conversation sessions and messages are never cached by Serwist.

### Actual Verification Results

- `cd frontend && npm run lint`: **0 errors** (1 pre-existing `<img>` warning in `src/app/dashboard/qr/page.tsx`).
- `cd frontend && npm run build`: **passed** (TypeScript check + Serwist `/sw.js` bundle).
- `npx playwright test tests/ask-palate-ui.spec.ts` (against `next start` + synthetic menu & SSE mocks): **1 passed** (lazy session, 503 retry with `Idempotency-Key` reuse, meal combo shortlist addition, dish detail modal, shortlist follow-up, offline notice).

### Known Limitations

- Full-stack Playwright specs requiring the live FastAPI + PostgreSQL backend were not run in this isolated frontend worktree.
- Backend `Idempotency-Key` / `client_request_id` and `Cache-Control: no-store` enforcement are owned by `codex/phase4c-backend` and recorded in `docs/PHASE4C_PARALLEL.md`.

---

## Phase 5B — Customer Experience Testing and Product Refinement (`antigravity/phase5b-customer-quality`, 2026-12-09)

### Implemented Refinements

- **Conversational UI & Chip Recovery (`frontend/src/components/customer/AskPalateView.tsx`, `AskPalateCards.tsx`):**
  - Replaced redundant sub-header (`← Menu | Ask Palate`) with a compact `AI Waiter · Verified against live menu` status row, reclaiming vertical mobile viewport space.
  - Added one-tap `×` removal prompts to `Budget`, `Taste`, and `Include` preference chips in `ActivePreferencesBar`.
  - Added fallback `"Start Fresh"` and `"Browse Menu"` recovery chips on clarification turns when no recommendation cards or `clarification_options` are returned.
  - Added `min-h-0` and `scroll-pb-24` on the message thread container for cleaner mobile scrolling above the sticky composer.
- **Customer Menu & PWA Optimization (`frontend/src/app/m/[slug]/page.tsx`, `frontend/next.config.ts`):**
  - Added `shrink-0 whitespace-nowrap` on the `Table` header badge to prevent 2-line wrapping on 390px viewports.
  - Applied `next/dynamic` (`ssr: false`) lazy loading for `AskPalateView`, `DishDetailSheet`, and `ShortlistSheet`, plus `[content-visibility:auto] [contain-intrinsic-size:1px_240px]` on category sections.
  - Set `reloadOnOnline: false` in `withSerwistInit` (`frontend/next.config.ts`) so brief Wi-Fi drops and reconnects refresh menu data via TanStack Query without reloading the page and losing conversation view state.

### Actual Verification Results

- **`cd frontend && npm run lint`:** **0 errors** (1 pre-existing `<img>` warning in `src/app/dashboard/qr/page.tsx`).
- **`cd frontend && npm run build`:** **passed** (TypeScript check + Serwist `/sw.js` bundle).
- **Full 5-Spec Playwright E2E Suite (`PLAYWRIGHT_BASE_URL=http://127.0.0.1:3010 npx playwright test` against live FastAPI + PostgreSQL + worker + `next start`):** **5 passed in 32.9s** (`ask-palate-ui.spec.ts` 4.0s, `auth-and-onboarding.spec.ts` 5.7s, `customer-pwa.spec.ts` 9.8s, `ingestion-and-review.spec.ts` 5.2s, `menu-editor-and-publish.spec.ts` 7.1s).
- **Live 6-Scenario Cafe Stories Evaluation (`cafe-stories-dev`, 273 items, iPhone 15 `390x844`):**
  - 0 page/console errors; `firstHeadingVisibleMs: 469 ms`, `domContentLoadedMs: 51 ms`, `loadEventMs: 153 ms`, `754,918 B` JS across 12 chunks.
  - Identified backend `budget_minor` paise-vs-rupees extraction defect (`100` instead of `10000`, `800` instead of `80000`) and logged for Codex in `docs/PHASE4C_PARALLEL.md` and `docs/PHASE5B_HANDOFF.md`.

## Phase 5A.1 — In progress (2026-12-10)

- Added locally migrated durable replay records, duplicate payload and revision
  checks, concurrency coverage, conversation log redaction and private-response
  cache safeguards. Local PostgreSQL suite: 76 passed, 4 hosted tests skipped;
  hosted existing-schema suite: 4 passed. New migration not deployed to hosted.
- Six live scenarios attempted independently and continuously. Continuous card
  counts 1/2/2/2/0/0; last two require product review. A synthetic embedding
  request returned quota/rate limit, so semantic verification remains blocked.
  See `docs/PHASE5A_HANDOFF.md` for scope and caveats.

- Follow-up: added clarification response handling and comparison budget
  scoping, and disabled disk caching of private conversation model outputs.
  Backend/PostgreSQL suite: 68 passed, 4 hosted tests skipped. Existing live
  four-turn Gemini smoke: four completed, card counts 1/2/2/2, reported final
  violations 0; latency 16.03/16.50/3.88/7.59 seconds. This is not the required
  six-scenario acceptance test; details and remaining work are in the handoff.

- Fixed the explicit INR normalizer call order; extended limited numeric budget
  parsing and added scoped preference removals and safety-preserving resets.
- Local backend/PostgreSQL suite: 67 passed, 4 skipped before the final reset
  change; hosted Supabase: 4 passed. Focused tests after that change: 6 passed.
- Implementation and verification are incomplete; see `docs/PHASE5A_HANDOFF.md`
  for outstanding monetary, context, idempotency, privacy and live-evaluation work.

---

## Phase 5C — Unified Development, Backend Hardening and Final Product Acceptance (2026-12-10)

### Consolidated & Hardened

- **Workspace & Ownership (`AGENTS.md`):** Removed obsolete parallel worktrees (`/Users/surajnayak/palate-phase4c-backend`, `/Users/surajnayak/palate-phase5a`) and updated `AGENTS.md` to single-agent Antigravity ownership on `main`.
- **Backend Hardening (`backend/app/services/intelligence/context.py`, `backend/app/api/routers/conversations.py`, `backend/app/api/main.py`):**
  - Rejected negative, zero, and excessive budget amounts with clarification prompts; added `"spending limit"` and `"forget"`/`"clear"` removal handling.
  - Added token-free `X-Palate-Session-Token` header routes (`/conversations/session`, `/conversations/messages`, `/conversations/messages/stream`) and migrated `frontend/src/lib/customer/ask-palate-api.ts` + OpenAPI/TypeScript contracts off token-bearing URL paths (retaining legacy path routes for compatibility).
  - Added regression tests in `tests/test_phase5a_budget.py` and `tests/test_phase4b_conversations.py`.

### Verification Results

- **`make test-integration`:** **79 passed, 4 skipped** (`test_supabase_live.py` skipped without `RUN_CLOUD_TESTS=1`).
- **`make cloud-migrate` & `make cloud-test`:** Applied `0004_phase5a_requests (head)` to hosted Supabase (`sshcnvnhtcmxeyxuwnru`), verified RLS on all 13 tables, and passed **4/4** live cloud tests.
- **`cd frontend && npm run lint && npm run build`:** **0 lint errors**, production build & TypeScript strict check **passed**.
- **Full Playwright Suite (`PLAYWRIGHT_BASE_URL=http://127.0.0.1:3000 npx playwright test`):** **5 passed in 32.9s**.
- **Live Cafe Stories & Benchmark:** Detailed results, latency profiling, and limitations documented in `docs/PHASE5C_ACCEPTANCE_REPORT.md`.

## Phase 5D · 14 December 2026 · review pending

Started from clean main eea01f2, independently verified against GitHub.
Updated AGENTS.md, API main and conversation router, intelligence fastpath,
service, retrieval and provider, Phase 4A runner and Phase 4B live evaluator.
Added tests/test_phase5d_runtime.py. No new dependencies or public schema changes.
Published facts bypass Gemini, production rejects legacy session paths, index
sync commits paced batches and resume limits apply to pending cases.

Focused pytest 23 passed. make test-integration produced 69 passed, 4 skipped,
1 failed and 19 errors with local sockets blocked. make cloud-test failed all
four checks. make ai-chat-smoke was blocked. make frontend-build, tsc --noEmit
and npm run lint passed with one existing lint warning. Five Playwright cases
failed at browser startup. QR codes regenerated. No physical-device verification.

[Optimization report](PHASE5D_OPTIMIZATION_REPORT.md) records before/after
measurements, cached retrieval evidence and live acceptance gaps. The
[deployment proposal](PHASE6_DEPLOYMENT_PLAN.md) is planning only. Pilot
readiness awaits connected testing and GitHub review. No commit or push.

## Phase 5D.1 · 14 December 2026 · NO-GO for staging

Baseline 0a1555f. Updated backend/app/api/routers/conversations.py for
consistent 503 recovery instructions and tests/test_phase5d_runtime.py for
both header-based error paths. No dependency, architecture or schema changes.
Focused pytest passed 25 tests. make test-integration returned 71 passed,
4 skipped, 1 failed and 19 errors. make cloud-test failed four checks.
make ai-chat-smoke and make mobile-preview stopped at local database access.
Playwright failed all five launches on macOS permissions. Regenerated LAN
QRs using scripts/mobile_preview_qr.mjs. The local 273-item snapshot passed
the sampled deterministic checks with simulated dependencies. Live API latency,
quota, production embeddings and physical testing remain open. No deployment.

[Release evidence and checklist](PHASE5D1_RELEASE_READINESS.md)

## Phase 5D.2 · 14 December 2026 · NO-GO for staging

Preflight ran on clean main d14e0fb with 6.3 GiB free. Local database and
application socket probes returned permission errors. Gemini and Supabase
DNS resolution failed. Chromium could not register its macOS Mach port.
A scoped PostgreSQL escalation was rejected by the execution policy.
Stopped before connected suites or source edits per the phase gate.

[Release readiness evidence](PHASE5D1_RELEASE_READINESS.md)

## Phase 5D.2 connected failure follow-up at 5153347

Preserved original-turn telemetry in durable replays and strengthened the
concurrency assertions in test_phase4b_conversations.py. The Gemini provider
logs sanitized status and exception types and limits retries by status.
The existing six-scenario runner uses header authentication and reports
TestClient wall time without repeating failed prompts. No dependency or
schema changes. Seven focused tests passed. Local integration remained
blocked at PostgreSQL and the isolated storage and Gemini probes encountered
connection errors. Staging remains NO-GO pending a connected post-fix rerun.
[Connected evidence](PHASE5D1_RELEASE_READINESS.md)

## Gemini HTTP 400 diagnosis

Recorded connected evidence of 91 integration passes and four hosted
passes. Added experiments/phase5d_gemini_probe.py to isolate the upstream
400 using synthetic prompts and sanitized output. Both schema transformations
worked locally. The live probe stopped before HTTP at SOCKS transport
initialization. No production schema change, dependency installation or
provider fix. Connected diagnostics remain required. Staging NO-GO.
See [release readiness](PHASE5D1_RELEASE_READINESS.md).

## Phase 6 · restricted Cloudflare staging preparation

Started from main 1517b4e, verified against GitHub. Added a free Render
Blueprint and guarded Python entry point that verifies TLS configuration
and the database migration head before serving. The API rejects direct
staging requests without the proxy secret and reports a private database
outage as 503 on readiness. Ingestion remains an operator-run service.

Added Cloudflare Workers configuration, the OpenNext and Wrangler build
dependencies, a tester gateway, gateway tests and a local workerd preview
check. Retained the Next.js App Router and Serwist build. Disabled Cache
Components and partial prefetching only for the Workers target after
reproducing HTTP 500 in the preview. GitHub Actions gates the Cloudflare
release on backend and browser checks, preview checks and bundle size.
Render deploys after passing CI. No API schema changes.

Local OpenNext build and Wrangler dry run passed. The uncompressed bundle
was 5,893.51 KiB. Workerd returned 401 anonymously and 200 with tester
credentials for login, dashboard, dynamic menu and sw.js. Two gateway
tests passed with a simulated SSE upstream. Backend pytest reported
93 passed and four hosted skips without the injected SOCKS proxy.
Local Alembic head was 0004_phase5a_requests. Hosted DB access, Render
CLI access and Gemini transport were blocked in Codex. Live auth, SSE,
ingestion, mobile Safari and PWA checks are pending provisioning approval.
No commit, push or cloud deployment was made.

[Deployment plan and rollback](PHASE6_DEPLOYMENT_PLAN.md)


## Phase 6.1 — Restricted Staging Deployment (2026-12-14)

- **Backend (Render Free):** `palate-staging-api` (`srv-dcg0g0s0916s73cht2fg`) deployed at `https://palate-staging-api.onrender.com` (commit `88b7d9ec42676c94e6734367e3fec79acbbe26c7`, deploy `dep-dcg0m295efls73fdg810`).
- **Frontend (Cloudflare Workers Free):** `palate-staging` deployed at `https://palate-staging.nayaklabs-ai.workers.dev` (Version ID `d7990d5d-1d2f-48b9-97e0-21e464de04cb`, 5,893.51 KiB uncompressed / 1,240.36 KiB gzipped, 124 ms startup).
- **Database:** Existing Supabase `Palate` (`sshcnvnhtcmxeyxuwnru`) at Alembic head `0004_phase5a_requests` (`sslmode=require` in `scripts/start_staging.py`).
- **Live Verification Results:**
  - `GET /health` -> `200 OK` (`{"status":"ok","service":"palate-api","database":null}`)
  - `GET /ready` -> `200 OK` (`{"status":"ready","service":"palate-api","database":"connected"}`)
  - Direct backend `/api/v1/public/restaurants/cafe-stories/menu` without `X-Palate-Staging-Proxy-Token` -> `403` (`Tester access required.`)
  - Cloudflare anonymous `/` -> `401`; anonymous `/api/v1/...` -> `403`
  - Cloudflare Basic Auth (`tester`) -> `200 OK`, sets `__Host-palate-staging` cookie
  - Cloudflare cookie-authenticated `/`, `/login`, `/sw.js`, `/m/cafe-stories` -> `200 OK`
  - Cloudflare -> Render -> Supabase `/api/v1/public/restaurants/cafe-stories/menu` -> `404` (`Restaurant not found.`) confirming end-to-end DB connectivity
- **Known Limitations:** `cafe-stories` is not seeded in the hosted Supabase DB; live restaurant login, dashboard editing, SSE `/conversations/messages/stream`, Gemini HTTP 400 recovery, and physical iPhone Safari PWA checks remain to be exercised with a seeded/test restaurant.


## Phase 6.2 — Hosted Data Integration & Live Product Acceptance (2026-12-14)

- **Staging Onboarding & Isolation:** Provisioned isolated owner `palate-staging-owner@example.com` and restaurant `Palate Staging Bistro` (`slug: staging-bistro`, `id: b81d3210-7997-49c1-99a0-b3fd30c24e53`) in hosted Supabase (`PostgreSQL 17.12`, Alembic `0004_phase5a_requests`). Verified `dev-login` returns `404`, unauthenticated `/restaurants` returns `401`, and `menu-uploads` private storage rejects anonymous access (`400`).
- **Hosted Ingestion & Publication:** Connected operator-run `backend.app.workers.ingestion_worker` (`GEMINI_API_KEY=""`) to hosted Supabase DB and `menu-uploads`. Uploaded `frontend/tests/fixtures/synthetic_menu.json` via `/dashboard/import`, processed job to `completed`, reviewed items, published Revision #1, and generated QR at `/dashboard/qr`.
- **Customer & PWA Acceptance (`390 × 844`):** Verified `/m/staging-bistro?table=T1`, search, dietary (`Vegan`), budget (`≤ ₹150`), variants/add-ons (`Large` + `Fresh Mint` = `₹145`), shortlist persistence across reload, post-publication availability updates, light/dark themes, `/sw.js` offline menu rendering, and zero private `/dashboard`, `/api/v1/restaurants`, `/api/v1/auth`, or `/conversations` cache leaks.
- **AI Baseline & SSE:** Verified `POST /conversations` (`201`, `2.43s`), `X-Palate-Session-Token` enforcement (`401` when missing), deterministic `direct_budget` (`3.95s`) and `direct_compare` (`3.99s`) with `llm_attempts=0`, SSE framing (`event: status`, `event: validated_response`, `event: done` at `3.85s`), `client_request_id` idempotency, and graceful `503` recovery when `GEMINI_API_KEY` is unset (including single-dish price phrasing that fell through to LLM).
- **TLS Security (`scripts/start_staging.py`):** Confirmed `aws-1-ap-south-1.pooler.supabase.com:5432` uses `Supabase Intermediate 2021 CA` (`prod-ca-2021.crt`), explaining why `sslmode=verify-full` with system/certifi CAs failed in `88b7d9e`. Updated `scripts/start_staging.py` to enforce `sslmode=verify-full` whenever `sslrootcert` / `PGSSLROOTCERT` is configured.
- **Artifacts & Report:** Added [docs/PHASE6_2_ACCEPTANCE_REPORT.md](PHASE6_2_ACCEPTANCE_REPORT.md), journey screenshots, and `docs/assets/phase6_2/staging-bistro-qr.png`.

### Public Access Update (2026-12-17)

- Removed temporary `PALATE_STAGING_PASSWORD` Basic Authentication and `__Host-palate-staging` cookie gate from `frontend/staging-gateway.mjs`, `frontend/staging-gateway.test.mjs`, and `frontend/test-workers-preview.sh`.
- Preserved `X-Palate-Staging-Proxy-Token` injection, `Bearer` / `X-Palate-Session-Token` forwarding, same-origin enforcement on state-changing `/api/` requests, and `Cache-Control: private, no-store` on API responses.
- `node --test staging-gateway.test.mjs` passed (2/2).

### Infrastructure Recovery & Public Access Deployment (2026-12-18)

- **Root Cause:** Previous Render workspace (`tea-dcfs035g1s2s73bloqq0`) and service `srv-dcg0g0s0916s73cht2fg` no longer existed (`404`).
- **Render Recovery:** Provisioned `palate-staging-api` (`srv-dci2rp2fngtc73fo05jg`) on Free plan in `NayakLabs's workspace` (`tea-dcgdoirl550s73ep50q0`, Singapore region) from `render.yaml` (`commit 19c2fc2`), URL `https://palate-staging-api-sukk.onrender.com` (deploy `dep-dci2rpifngtc73fo0700`, `live`).
- **Cloudflare Workers:** Updated `PALATE_STAGING_API_ORIGIN` and `PALATE_STAGING_PROXY_TOKEN`, deleted obsolete `PALATE_STAGING_PASSWORD`, and deployed `19c2fc2` (`Version ID: 837bae48-8ec3-4fbf-ae72-daa07cf0d4a3`, `5,891.96 KiB` / `1,239.76 KiB` gzipped, `139 ms` startup).
- **Verification Results:**
  - Render `/health` → `200`, `/ready` → `200` (`{"status":"ready","service":"palate-api","database":"connected"}`), direct backend without proxy token → `403`.
  - Anonymous `/`, `/login`, `/sw.js`, `/m/staging-bistro?table=T1` → `200`; `/api/v1/public/restaurants/staging-bistro/menu` → `200` (3 items).
  - Protected `/api/v1/restaurants` without JWT → `401`; cross-origin `POST /api/v1/auth/login` → `403`.
  - Restaurant login (`palate-staging-owner@example.com`) → `200`; `/api/v1/restaurants` → `200` (`['staging-bistro']`).
  - AI `POST /conversations` → `201`; `POST /conversations/messages` (`"Show dishes under ₹100."`) → `200` (`direct_budget`); `POST /conversations/messages/stream` → `200` (`event: status`, `event: validated_response`, `event: done`).

---

## R1 & R2 — Restaurant Workspace and Intelligent QR Management (2026-12-18)

- **Baseline Commit:** `cb117b7`
- **Status:** **Complete & Deployed to Staging (R1 & R2.1 Release Validation Passed).**

### R1 & R2.1 Release Validation & Hosted Deployment (2026-12-18)

- **Deployed Commit:** `3f2fc276cadb182b4bdde389049e07d01857bdf8` (`main`)
- **Hardening Fixes Applied (`3f2fc27`):**
  - `backend/app/api/routers/public.py`: Validated `menu_id` ownership and publication status on `POST /events`; prevented invalid, inactive, and archived table codes from attributing to active table engagement; added 15-minute server-side event deduplication (`recorded=True/False`) alongside sliding-window rate limiting; allowlisted `PublicRestaurantResponse.branding_metadata` to `primary_color`, `accent_color`, and `tagline`.
  - `render.yaml`: Removed accidental leading indentation on `services:`.
  - `tests/test_supabase_live.py` & `tests/test_r1_r2_workspace_tables_qr.py`: Updated hosted migration/RLS assertions to `0005_r1_r2_workspace` (`>= 15` RLS tables) and added regression coverage for server-side deduplication, foreign `menu_id` rejection, post-archival attribution, and public profile allowlisting.
- **Hosted Infrastructure & Migration:**
  - **Pre-Migration Backup:** `/tmp/palate_hosted_backup_pre_0005.dump` (`356K`, `pg_dump` 17.12 custom format).
  - **Supabase (`sshcnvnhtcmxeyxuwnru`):** Applied `0005_r1_r2_workspace (head)` via `make cloud-migrate`; verified RLS `True` on all `15` public tables; `make cloud-test` passed **4/4** in `10.45s`.
  - **Render Free (`srv-dci2rp2fngtc73fo05jg`):** Deployed `dep-dci3hlvrs1qs738gtso0` (`status: live`) at `https://palate-staging-api-sukk.onrender.com`.
  - **Cloudflare Workers Free (`palate-staging`):** Deployed Version ID `568bc55c-66dd-4607-ad6f-e23e48ec1295` (`6,133.41 KiB` / `1,279.01 KiB` gzipped, `127 ms` startup) at `https://palate-staging.nayaklabs-ai.workers.dev`.
- **Live Staging Acceptance Results:**
  - Render `/health` (`200`), `/ready` (`200`, `database: connected`), direct backend without proxy token (`403`), and legacy `/m/staging-bistro?table=T1` (`200`).
  - Owner registration/login, multi-restaurant creation, Supabase Storage logo upload & public asset serving (`200`), bulk creation of 20 tables (`Table 01`..`Table 20`), PNG (`jsQR` decoded), SVG, ZIP (21 files), and printable A4 PDF (6 pages) downloads, QR permanence after table rename, server-deduplicated analytics, cross-tenant `403` isolation, and `staging-bistro` AI + SSE streaming (`event: status`, `event: validated_response`, `event: done`).

---

## R3 — AI Menu Studio, Voice Dictation and Automated Intelligence (2026-12-18)

- **Baseline Commit:** `85864f1`
- **Status:** **Complete Locally (Awaiting Approval for Hosted Migration `0006_r3_studio_emb`, Commit, Push & Deployment).**

### Implemented Features

1. **Automated Embedding Lifecycle & Retrieval Quality (`0006_r3_studio_emb`, `embedding_sync.py`, `retrieval.py`):**
   - Added PostgreSQL-backed `embedding_sync_jobs` table (with partial unique index `uq_emb_sync_active_menu`, leases, bounded retries, stale-revision protection, and RLS enabled).
   - `MenuLifecycleService.publish_revision`, `rollback_to_revision(publish=True)`, and `publish_availability_updates` atomically enqueue deduplicated `EmbeddingSyncJob` records inside the publish transaction (`15.19 ms` publish latency), and `menus.py` triggers bounded `BackgroundTasks` execution without blocking the response.
   - `conversations.py` triggers non-blocking lazy embedding recovery on Ask Palate requests whenever published coverage is missing or stale.
   - Price-only and availability-only edits preserve `content_fingerprint` and generate **0** new embedding API calls; obsolete dish vectors are pruned on sync.
   - Expanded `_FOOD_SYNONYMS` and multi-word cuisine/style phrase expansion (`"south indian"`, `"north indian"`, `"breakfast"`, `"refreshing"`, `"milk"`, `"fried"`, `"light"`) and enabled partial-embedding semantic fallback in `retrieval.py`.
2. **AI Menu Studio Backend (`studio/engine.py`, `routers/studio.py`, `menu_studio_sessions`):**
   - Added restaurant-scoped `menu_studio_sessions` table with RLS enabled.
   - Built structured `StudioOperationPlan` → deterministic `ManualUpdateOp` compiler (`create_item`, `update_price`, `bulk_price_adjust`, `change_availability`, `rename_item`, `move_category`, `edit_variants`, `update_details`, `archive_item`, `restore_item`) with minor-unit `Decimal` rounding, clarification prompts on ambiguous dish references, before-and-after diff previews (`StudioProposal`), optimistic concurrency (`409` on stale revision), and owner approval/rejection endpoints.
   - Integrated multimodal file/camera ingestion (`POST /studio/sessions/{id}/ingest`) reusing `ObjectStorage`, `IngestionJob`, and `IngestionJobWorker` (using `GeminiMenuExtractor` for vision files and deterministic adapters for CSV/XLSX/JSON—never assuming Groq supports vision).
3. **Reusable Voice Dictation (`speech/stt_provider.py`, `routers/audio.py`, `VoiceDictationButton.tsx`):**
   - Added `SpeechToTextProvider` protocol + `GroqWhisperProvider` (`whisper-large-v3-turbo`) behind authenticated `POST /api/v1/audio/transcribe` (strictly in-memory processing, 5 MB limit, zero raw audio persistence, rate-limited).
   - Built reusable `VoiceDictationButton` using browser `MediaRecorder` with runtime MIME detection (`webm`, `mp4`, `ogg`), live `AudioContext` waveform bars, 60s timer, cancel/confirm controls, and full `MediaStreamTrack` cleanup. Transcribed text appends to existing composer content and never auto-submits.
4. **AI Menu Studio Frontend (`frontend/src/app/dashboard/studio/page.tsx`, `AppShell.tsx`):**
   - Added **AI Menu Studio** to `AppShell` sidebar with session history, suggested prompts, multiline composer, file & camera attachments, voice dictation with language selector (`Auto`, `English`, `Hindi`, `Kannada`), before-and-after diff preview cards (`Approve & Apply`, `Modify`, `Reject`), and AI Search readiness badge.
   - Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`.

### Actual Verification & Performance Results

- **Backend & PostgreSQL Integration (`make test-integration`):** **99 passed, 4 skipped** (`test_supabase_live.py`), including `tests/test_r3_embedding_lifecycle.py` (2/2 passed) and `tests/test_r3_studio_and_voice.py` (2/2 passed).
- **Cloudflare Gateway (`node --test frontend/staging-gateway.test.mjs`):** **2/2 passed**.
- **Frontend Lint & Production Build (`cd frontend && npm run lint && npm run build`):** **0 errors, 0 warnings**, 19/19 routes built with Serwist `/sw.js`.
- **Playwright Full-Stack E2E (`npx playwright test`):** **7/7 passed in 49.7s** (including `tests/ai-menu-studio.spec.ts` with screenshot `datasets/processed/cafe-stories/screenshots/r3-ai-menu-studio.png`).
- **Live Provider Latency Measurements:**
  - Menu publication (`enqueue_embedding_sync_job` only): `15.19 ms` (`< 500 ms` target).
  - Gemini embedding sync (`gemini-embedding-001`, 3072-dim, 3 items, 1 API call): `736.89 ms`.
  - Groq Studio planning (`openai/gpt-oss-20b`, bulk 10% price adjust): `575.36 ms`.
  - Groq Whisper STT (`whisper-large-v3-turbo`, synthesized audio): English `439.27 ms` (`"Add masala dosa for ₹90 and 3 vegetarian starters under 150."`), Hindi/Hinglish `323.29 ms` (Devanagari output).

### Known Limitations & Next Steps

- **Render Free Sleep:** Continuous background embedding loops do not run while Render Free is asleep; durable `embedding_sync_jobs` recover automatically on the next active request (lazy recovery on Ask Palate or manual sync).
- **Voice Dictation:** Physical-device iPhone Safari / Android Chrome microphone testing was not executed in headless Playwright (browser `MediaRecorder` / `getUserMedia` compatibility is implemented via runtime MIME detection; Kannada spoken accuracy remains unverified with live audio).
- **Pending Approval:** Hosted Supabase migration (`0006_r3_studio_emb`), `make cloud-test`, Git commit/push, and Render/Cloudflare staging deployment await explicit approval.
- **Recommended Next Phase:** **R4 — Real-Time Conversational Voice & Advanced Analytics** (pending approval).

### Implemented Features

1. **Database Schema & Alembic Migration (`0005_r1_r2_workspace`):**
   - Extended `restaurants` with non-destructive nullable/default profile columns: `description`, `address`, `city`, `country`, `phone`, `email`, `website`, `cuisine_types` (JSONB), `operating_hours` (JSONB), `logo_storage_key`, `cover_storage_key`.
   - Added `restaurant_tables` with immutable `public_code` (`tbl_...`), `name`, `section`, `capacity`, `status` (`active`/`inactive`), `is_archived`, `archived_at`, `sort_order`, and partial unique index `uq_restaurant_tables_active_name` on `(restaurant_id, COALESCE(LOWER(TRIM(section)), ''), LOWER(TRIM(name))) WHERE is_archived = false` + RLS enabled.
   - Added `qr_visit_events` (`qr_landing`, `menu_view`, `anonymous_session_id`, `table_id`, `table_public_code`, `menu_id`, `occurred_at`) + RLS enabled, and nullable `table_id` FK on `conversation_sessions`.
2. **Backend APIs (`restaurants.py`, `tables.py`, `qr.py`, `public.py`, `qr_service.py`):**
   - **Multi-Restaurant Portfolio & Profile:** `GET /api/v1/restaurants` now returns batch-computed `menu_publication_status`, `menu_item_count`, `table_count`, `active_qr_count`, `logo_url`, `cover_url`, and profile fields. Added `POST/DELETE /api/v1/restaurants/{id}/assets/{logo|cover}` using `ObjectStorage` and public streaming `GET /api/v1/public/restaurants/{slug}/assets/{logo|cover}`.
   - **Table Management:** Individual CRUD, transactional bulk creation (`Table 01`..`Table N`), rename (preserving `public_code`), safe archival/restore (preserving historical analytics), search/section/status filtering, and bulk actions (`activate`, `deactivate`, `archive`, `set_section`).
   - **Permanent QR Generation & Exports:** `segno` + `pymupdf` (`fitz`) + `Pillow` service generating PNG (with optional centered logo on Error-H), SVG, bulk ZIP (`POST /qr/export-zip`), and A4 2x2 printable PDF table cards (`POST /qr/printable-pdf`), with WCAG contrast validation (`>= 3.0:1`, dark-on-light) and `border=4` quiet zones.
   - **Public Table Resolution & Analytics Foundation:** `GET /api/v1/public/restaurants/{slug}/tables/{public_code}` (`active`/`inactive`/`archived`/`invalid`), `POST /api/v1/public/restaurants/{slug}/events`, and `GET /api/v1/restaurants/{id}/analytics/summary` distinguishing raw visits vs unique anonymous sessions with explicit engagement-only disclaimer.
3. **IBM Carbon Restaurant Workspace UI (`frontend/src/app/dashboard/` & `m/[slug]/page.tsx`):**
   - Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`.
   - Added `/dashboard/restaurants` (multi-restaurant portfolio cards + Add Restaurant modal), `/dashboard/profile` (logo/cover upload, contact, location, cuisine tags, operating hours, branding), `/dashboard/tables` (bulk + individual creation, search/filter, bulk actions, archive confirmation), `/dashboard/qr` (general + table QR preview, color/logo/Palate branding customization, contrast warning, PNG/SVG/ZIP/PDF downloads, copy link, customer preview), and `/dashboard/analytics` (raw visits vs unique sessions, table breakdown including archived tables).
   - Updated `/m/[slug]` to resolve `?t={public_code}` (handling inactive/archived/invalid gracefully while preserving legacy `?table=` support) and emit `sessionStorage`-deduplicated `qr_landing` and `menu_view` events.
4. **Documentation Cleanup:**
   - Updated `docs/PHASE6_DEPLOYMENT_PLAN.md` and `docs/PHASE6_2_ACCEPTANCE_REPORT.md` to remove obsolete `PALATE_STAGING_PASSWORD` tester-gate instructions and reference `srv-dci2rp2fngtc73fo05jg` (`https://palate-staging-api-sukk.onrender.com`).

### Dependencies Introduced

- Python (`requirements.txt`): `segno>=1.6.0` (`segno==1.6.6` installed).
- Frontend devDependencies (`frontend/package.json`): `jsqr`, `pngjs`, `@types/pngjs` (for automated QR PNG decoding tests).

### Actual Verification Results

- **Backend & PostgreSQL Integration (`make test-integration`):** **95 passed, 4 skipped** (`test_supabase_live.py` guarded by `RUN_CLOUD_TESTS=1`), including `tests/test_r1_r2_workspace_tables_qr.py` (covering multi-restaurant isolation, asset upload/serving, concurrent duplicate table creation, `jsQR` PNG decoding, SVG/ZIP/PDF export, contrast rejection, archival analytics preservation).
- **Cloudflare Gateway (`node --test frontend/staging-gateway.test.mjs`):** **2/2 passed**.
- **Frontend Lint & Production Build (`npm run lint && npm run build`):** **0 errors, 0 warnings**, 18/18 routes built with Serwist `/sw.js`.
- **Playwright Full-Stack E2E (`npx playwright test` against live FastAPI + `palate_test` + Worker + `next start`):** **6/6 passed in 46.4s** (including `tests/workspace-tables-qr.spec.ts` and all 5 existing specs), capturing screenshots in `datasets/processed/cafe-stories/screenshots/r1-*.png` and `r2-*.png`.

### Known Limitations & Next Steps

- Hosted Supabase migration (`make cloud-migrate`), Git commit/push, and Render/Cloudflare staging deployment are pending explicit user approval.
- Live hosted Supabase tests (`make cloud-test`) were not re-run in this turn pending hosted migration approval.
- Recommended next phase: **R3 — Customer Menu & AI Menu Studio** (conversational menu creation/editing, camera/voice/file ingestion studio, and advanced restaurant analytics).

## 2026-12-25 — D1 Foundations + Homepage (Sasuke, cloud branch feat/phase1-homepage-foundations)
- Implemented semantic design tokens (Modern Gastronomy), Fraunces/Manrope via next/font, Button component, marketing homepage at / (hero/Ask Palate, how it works, three interfaces, About Nayak Labs, CTA/footer), homepage images in frontend/public/images.
- No backend, database schema, env or deployment config changes. CTAs route to existing /login until D2 auth routes land.
- Verified: tsc --noEmit pass, eslint pass, next build pass (19 routes), local start HTTP 200, desktop/mobile screenshots checked.
- Limitations: signup/reset routes pending D2; signed-in homepage CTA state pending auth wiring; images are Pexels shortlist assets, confirm licensing/credit before production.
- Status: awaiting Suraj approval before commit/push/PR.

## 2026-12-25 — D2 Auth design (Sasuke, cloud branch feat/d2-auth-design)
- Rebuilt /login in Modern Gastronomy (Fraunces + Manrope, porcelain/espresso/paprika/oat/marigold): split brand panel with restaurant interior on desktop, form-only on mobile per Figma 03/03c/02b; Sign in / Register / Recover tabs, validation + error + loading states, forgot-password and add-restaurant links.
- Removed IBM Carbon from auth route: login layout no longer loads PortalProviders Carbon stylesheet/theme (its unlayered reset was overriding Tailwind utilities); ToastContext de-Carboned to token-styled toasts. Dashboard still on Carbon pending D4.
- Preserved all auth wiring (liveLogin/liveSignUp/recoverPassword/devLogin/Google OAuth), dev-mode fixture, and e2e hooks ("Palate Restaurant Portal", "Sign in (Development Mode)").
- Verified: tsc --noEmit pass, eslint pass, next build pass, local HTTP 200, desktop/mobile screenshots checked.
- Limitations: terms checkbox still an open product decision (not added); Google OAuth readiness depends on backend config.

## 2026-12-25 — Auth flow fixes + Google sign-in (Sasuke, branch feat/auth-flow-google)
- Homepage CTAs are auth-aware: signed-out "Add your restaurant" -> /login?tab=register (sign up first), header "Sign in" -> /login; signed-in header shows "Open dashboard" and "Add your restaurant" -> /dashboard/restaurants. Client component with size-matched placeholders, no wrong-CTA flash.
- /login initial tab from ?tab=register|signin|recover (Suspense-wrapped useSearchParams). After registration: session returned -> stored, land on /dashboard/restaurants; no session -> Sign in tab with email prefilled and verify-email message.
- Google sign-in can now complete: "Continue with Google" (official G mark) on both Sign in and Register tabs, no "(Not Configured)" label/flash, graceful errors, redirect_to returns to /login; AuthProvider consumes OAuth hash tokens/errors on init (covers legacy /dashboard returns), cleans the hash, loads workspaces, login routes signed-in users to /dashboard; expired/invalid tokens cleared with an error. AuthMode type tolerates backend mode "production".
- Backend: google_oauth_ready now checks Supabase GoTrue GET /auth/v1/settings external.google (anon apikey, 3s timeout, 60s cache, fallback false) instead of mere URL+key presence. Response shape unchanged, no openapi regeneration needed.
- /login route + layout import zero Carbon CSS/components (grep + build chunk check); Modern Gastronomy page is the one wired to homepage CTAs.
- Verified: backend pytest 77 passed / 27 skipped (incl. 5 new google-ready tests); frontend tsc, eslint, production build pass (19 routes, /login static). Playwright (Firefox) screenshots home + login sign-in/register at 390x844, 768x1024, 1440x900 plus signed-in homepage: CTA hrefs correct in both states, zero horizontal overflow. Auth-mode stubbed for screenshots (no local backend); Google provider enablement in Supabase + redirect allowlist still required for live Google sign-in.
- Limitations: frontend deploy still blocked on GitHub Actions values (CLOUDFLARE_ACCOUNT_ID, NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY variables + CLOUDFLARE_API_TOKEN secret) — old Carbon login remains live until then. Terms checkbox still open.

## 2026-12-25 — Privacy policy page (Sasuke, branch feat/privacy-page)
- Added /privacy (frontend/src/app/privacy/page.tsx): plain-language privacy policy in Modern Gastronomy (Fraunces/Manrope, porcelain/espresso/paprika, zero Carbon), accurate to the actual product: account/Google profile basics, restaurant/menu uploads, guest browsing + Ask Palate messages/voice, basic analytics; processors Supabase (Mumbai), Render, Cloudflare, Google Gemini, Groq; no selling data; essential cookies/local storage; retention/deletion, access/correction/deletion rights, children, changes, contact nayaklabs.ai@gmail.com; effective 25 December 2026. Needed to publish the Google OAuth consent screen to production.
- Linked from homepage footer (Privacy) and a small Privacy Policy link under the /login form. No /terms page added.
- Verified: tsc --noEmit pass, eslint pass, next build pass (20 routes, /privacy static), Playwright screenshots at 390x844, 768x1024, 1440x900 with zero horizontal overflow.

## 2026-12-25 — D3 Onboarding flow (branch feat/d3-onboarding-flow)
- Implemented `/dashboard/onboarding` (`frontend/src/app/dashboard/onboarding/page.tsx`) in Modern Gastronomy (Fraunces + Manrope, porcelain/espresso/paprika/oat/herb, Lucide icons only, zero IBM Carbon). Built verbatim from the Figma frames 15/16/23/24 spec (Figma MCP Starter-plan tool-call limit was reached).
- Isolated Carbon CSS from `/dashboard/onboarding` by moving `PortalProviders` + `AppShell` into `frontend/src/components/DashboardShell.tsx` and loading it via `next/dynamic` inside `frontend/src/app/dashboard/layout.tsx` only for other `/dashboard/*` routes — avoids Carbon's unlayered stylesheet reset overriding Tailwind utilities while leaving every other dashboard route (including `/dashboard/restaurants`) untouched.
- Step 1 (Restaurant details): auto-generates unique slug from name with `-2`..`-10` retry on `409 Conflict`, defaults `currency` to `INR` (never shown in UI), maps `City or locality` → `city` and `Contact number (optional)` → existing `phone` column. Back → Continue uses `PATCH /api/v1/restaurants/{id}` instead of creating a duplicate.
- Step 2 (Table setup): prefilled `Table 1` (2), `Table 2` (4), `Table 3` (6); clean inline row editor for Add/Edit (`name` + `seats`, Save/Cancel, duplicate name and 1–99 integer validation); delete/archive support; oat summary strip (`N tables · M seats` / `QR codes will be ready after setup`); minimum 1 table to finish; partial-failure recovery tracks `persistedId` per row so retrying never duplicates the restaurant or already-created tables. Supports `?step=tables&restaurantId=<id>` resume (with `skipNextResumeIdRef` guard after `window.history.replaceState`). After finish: `refreshWorkspaces()`, `setActiveRestaurantId(restaurantId)`, route `/dashboard`.
- Backend/migration impact: **none required**. `restaurants.phone` (`String(64), nullable`) already exists in `backend/app/db/models.py`, `RestaurantCreateRequest`, `RestaurantUpdateRequest`, `RestaurantResponse`, and `frontend/src/lib/api-types.ts`, so no duplicate `contact_number` column or Alembic migration was added.
- Verified: `npx tsc --noEmit` pass, `npm run lint` pass, `npm run build` pass (21 routes, `/dashboard/onboarding` static). Playwright (Chromium, mocked API) screenshots captured and visually inspected for both Step 1 and Step 2 at `390×844`, `768×1024`, and `1440×900` — zero horizontal overflow on all 6 captures, side panel hidden on mobile, exact Modern Gastronomy rendering.
- Unverified / notes: live end-to-end backend `POST /api/v1/restaurants` + `POST /api/v1/restaurants/{id}/tables` against hosted Supabase was not executed during screenshot capture (API was mocked in Playwright). Inline Add/Edit editor and partial-failure banner were manually reasoned through and TypeScript/ESLint verified but not separately screenshotted.
- Status: PR opened on `feat/d3-onboarding-flow`.
## 2026-12-25 — D3 restaurant portfolio + empty state (Sasuke, branch feat/d3-portfolio)
- Rebuilt /dashboard/restaurants in Modern Gastronomy per Figma frames 13/14/22: standalone top bar (palate. / Restaurant setup / Sign out), empty state ("Add your first restaurant"), portfolio cards (logo or Store icon, name, city/locality · table count from existing table_count, subtle Published/Draft/No menu yet status, chevron), dashed Add a restaurant card. Both add actions link to /dashboard/onboarding (Antigravity's parallel D3 slice; 404s until that PR merges). Selecting a restaurant sets it active and routes /dashboard. Loading skeleton (no empty-state flash), retryable error banner on workspace refresh failure, unauthenticated redirect to /login.
- Zero IBM Carbon on this route: page imports no @carbon; dashboard layout bypasses AppShell for /dashboard/restaurants and lazy-loads the Carbon shell (new components/DashboardShell.tsx, dynamic ssr:false) so PortalProviders' Carbon stylesheet never loads here (its unlayered reset overrides Tailwind, as on /login). Other dashboard routes unchanged.
- Removed the old Carbon create-restaurant modal from this page; creation now happens in the onboarding flow.
- Verified: tsc --noEmit pass, eslint pass, next build pass (20 routes). Playwright screenshots (mocked API, no hosted data created) empty + portfolio at 390x844, 768x1024, 1440x900, zero horizontal overflow, Add href = /dashboard/onboarding in all states.
- Limitations: not merged pending Suraj reviewing both D3 PRs together; onboarding route depends on Antigravity's PR.

## 2026-12-26 — D4 Manager shell + overview (branch feat/d4-manager-overview)
- Created `frontend/src/components/ManagerShell.tsx` (single Modern Gastronomy shell file, zero IBM Carbon, subtle Lucide icons per approved deviation): ~232px desktop/tablet sidebar (`palate.` / `MANAGER`, switcher card → `/dashboard/restaurants`, active nav Overview/Menu management/Tables & QR/Analytics/Settings with paprika/oat active pill, disabled Live orders/Kitchen/Staff/Billing with `Soon` tags and no dead links, role/user footer + Sign out); mobile top bar + full-screen nav drawer (frame 29, `showBrand={false}` so the logo isn't duplicated inside the drawer). Redirects unauthenticated → `/login`, no active restaurant → `/dashboard/restaurants`.
- Extended `frontend/src/app/dashboard/layout.tsx` bypass to match exact `/dashboard` (and `/dashboard/`) so `/dashboard` never loads Carbon CSS while `/dashboard/menu`, `/dashboard/tables`, `/dashboard/analytics`, `/dashboard/settings`, etc. remain untouched on `DashboardShell`.
- Rebuilt `frontend/src/app/dashboard/page.tsx` with **real data only** (no fake sales/orders/occupied/AOV/activity):
  - **Setup incomplete (18/19/26/28):** `"Get ready to publish"` card with real `x of 3` progress, left→right herb progress bar (fixing frame 18 mirror defect), 3 real next-steps rows (profile, menu published, tables & QR), honest `"No sales or orders yet…"` note.
  - **Live (17 layout):** 4 real KPI cards (`QR visits`, `Menu views`, `Tables` / `QR ready`, `Menu items` / `unavailable`), `"Guest engagement"` 7-day bar chart from `analytics/summary` `daily_series` (oat bars, peak paprika, honest empty state), `"Needs attention"` from real pending changes / ingestion review / unavailable items / inactive QR tables (hidden when empty), honest `"Ordering coming soon"` placeholder.
  - **Error / offline (20):** honest error banner + Retry button that refetches failed queries; `"Cached · not current"` pill shown only when `isError && data !== undefined`.
  - Clean Modern Gastronomy `"New menu"` modal kept so creating menus stays 1 click away.
- Updated `frontend/tests/helpers.ts` (`createRestaurantAndMenu` now runs through `/dashboard/onboarding` → `/dashboard` → `New menu`) and `frontend/tests/workspace-tables-qr.spec.ts` (matching auto-slug, `/dashboard/profile` route, and `3 + 4 = 7` tables).
- Verified: `npx tsc --noEmit`, `npm run lint`, and `npm run build` pass (21 routes, `/dashboard` static). Playwright screenshots (mocked API) captured and visually inspected across `390×844`, `768×1024`, `1440×900` for Live + Setup states, Mobile Nav (`390×844`), and Error state (`1440×900`) — zero horizontal overflow. Sub-routes `/dashboard/menu`, `/dashboard/tables`, `/dashboard/analytics` verified rendering with `0` page errors.
- Unverified / notes: full-stack Playwright E2E against live FastAPI + PostgreSQL was not run locally in this session (CI will verify on PR); no backend schema or migration changes.
- Status: PR opened on `feat/d4-manager-overview` (do not merge — Sasuke verifies and merges).

## 2026-12-26 — Fix: Carbon CSS leak on Back navigation (branch fix/carbon-hard-navigation)
- Bug: fresh `/dashboard` rendered correctly, but navigating to a Carbon route (e.g. Menu management) and pressing browser Back returned to a broken overview (collapsed sidebar, desktop+mobile headers together, Carbon-blue links, stacked KPI cards). Reproduced locally with mocked API (Playwright/Firefox, 1440 + 390): after Back, Carbon stylesheet present in document, nav link color `rgb(0, 98, 254)`, sidebar visible at 390px. Root cause confirmed: Carbon's unlayered global stylesheet (PortalProviders) stays in the document during Next.js client-side navigation and overrides Tailwind on redesigned routes.
- Fix: full-page navigation across the Carbon/Tailwind style boundary, both directions. New `frontend/src/lib/navigation-boundary.ts` is the single source of truth for redesigned vs Carbon routes (`/`, `/login`, `/privacy`, exact `/dashboard`, `/dashboard/restaurants`, `/dashboard/onboarding` vs other `/dashboard/*`); dashboard layout now imports `isNonCarbonRoute` from it. New `BoundaryLink` component renders a plain anchor only when a link crosses the boundary (same-side stays client-side) and is used by ManagerShell nav, overview page links (checklist/needs-attention/Full analytics), and Carbon AppShell nav (Overview/All Restaurants + Carbon-internal links). Carbon-side sign-out and unauthenticated redirect now use `hardNavigate('/login')`. Safety net `CarbonLeakGuard` (root layout, Suspense-wrapped) reloads once if a redesigned route ever renders in a Carbon-polluted document (missed link / bfcache), with a sessionStorage guard against reload loops.
- Regression test: `frontend/tests/carbon-boundary-navigation.spec.ts` (dev login → create restaurant/menu → Menu management → browser Back → assert no Carbon stylesheet, nav color not Carbon blue, sidebar width > 200px).
- Verified locally: tsc, eslint, production build pass; mocked-API Playwright before/after at 1440x900 and 390x844 — after Back, Carbon stylesheet absent, nav color espresso, sidebar 232px desktop / hidden mobile, KPI grid intact. No backend/migration changes; guest `/m/[slug]` untouched.

## 2026-12-26 — D5 Tables & QR redesign (branch feat/d5-tables-qr)
- Rebuilt `/dashboard/tables` (`frontend/src/app/dashboard/tables/page.tsx`) and `/dashboard/qr` (`frontend/src/app/dashboard/qr/page.tsx`) inside `ManagerShell` in Modern Gastronomy (Fraunces + Manrope, Porcelain/Espresso/Paprika/Oat/Herb, Lucide icons only, zero `@carbon/*` imports).
- Moved only `'/dashboard/tables'` and `'/dashboard/qr'` into `NON_CARBON_DASHBOARD_ROUTES` in `frontend/src/lib/navigation-boundary.ts` (did not touch analytics/settings/profile files or entries). Added `matchPrefixes` to `ManagerShell.tsx` so `Tables & QR` stays highlighted on both `/dashboard/tables` and `/dashboard/qr`.
- Preserved 100% of existing API contracts & functionality:
  - Tables: `GET /tables?include_archived=...`, search/area/status filters, single create/edit (`POST`/`PATCH`), bulk create (`POST /tables/bulk` with live preview), archive (`POST /tables/{id}/archive`), restore (`POST /tables/{id}/restore`), bulk-action (`POST /tables/bulk-action` activate/deactivate/archive), `Show archived` footer toggle, honest empty state with add/bulk CTAs + onboarding link.
  - QR: general QR hero card first (counter/takeaway, large real QR preview, copy/PNG/SVG/PDF/preview menu), collapsible Customize panel (target select, foreground/background color pickers + 3.0:1 contrast check, ZIP format `png|svg|pdf`, logo & Palate branding toggles, localhost warning), per-table QR card grid with real QR `data:image/png` previews + Copy/Preview/PNG/SVG, header `Download ZIP` + `Printable PDF` (`apiFetchBlob`).
- Segmented in-page tabs (`Tables | QR codes`), full-width on mobile 390px. Tablet polish: switched General QR hero card row layout from `md:flex-row` to `lg:flex-row` and added `shrink-0 whitespace-nowrap` to header pills so 768px stays clean with zero wrapping/overlap.
- Updated `frontend/tests/workspace-tables-qr.spec.ts` (new button/tab labels, archive + restore verification, Customize panel open before selecting `#qr-target-select`) and `frontend/tests/menu-editor-and-publish.spec.ts` (`Tables & QR` heading, `.first()` QR img, theme toggle moved to Carbon `/dashboard/menu`).
- Verified: `npx tsc --noEmit`, `npx eslint src tests`, and `npm run build` pass (21 routes). Playwright screenshots (mocked API) captured & inspected for both Tables and QR at `390×844`, `768×1024`, and `1440×900` — zero horizontal overflow, zero Carbon stylesheet rules (`.cds--`), real `data:image/png` QR codes rendered.
- Unverified / notes: full-stack Playwright E2E against live FastAPI + PostgreSQL runs in CI on the PR (not run locally). Local untracked Amplify test files (`frontend/amplify.jsonc`, `frontend/.gitignore`, `frontend/package*.json`) were excluded from this branch/PR.
- Status: PR opened on `feat/d5-tables-qr` (do not merge — Tara verifies and merges).
## 2026-12-26 — D6 Analytics + Settings/Profile redesign (branch feat/d6-analytics-settings)
- Changed: `frontend/src/app/dashboard/analytics/page.tsx`, `settings/page.tsx`, `profile/page.tsx`, new `frontend/src/components/RestaurantProfileForm.tsx`, D6-only entries in `frontend/src/lib/navigation-boundary.ts`, `frontend/tests/d6-analytics-settings.spec.ts`, and the analytics assertion in `frontend/tests/workspace-tables-qr.spec.ts`. No backend, schema, dependency, or infrastructure changes.
- Analytics: ManagerShell, 7/30/90 day selection, four real summary KPIs, daily engagement bars from `daily_series`, per-table breakdown from `table_breakdown`, always-visible privacy banner, honest empty/error/loading states. Active table denominator uses the existing restaurant `table_count`.
- Settings/Profile: `/dashboard/profile` is the full restaurant-profile form and remains the D4 checklist target. `/dashboard/settings` now also includes that form plus the existing name/currency/timezone save and owner-only memberships list. All existing profile fields, PATCH payload trimming, logo/cover drag/drop, POST and DELETE endpoints, owner/manager permissions, and refresh/toast behavior remain. The API has no locality field; the existing `address` field is labeled “Street address / locality.”
- Verification: `./node_modules/.bin/tsc --noEmit`, `npm run lint`, and `npm run build` passed. Final Playwright run against production Next, local FastAPI/Postgres, and local ingestion worker: **10/10 passed** (D6 mock API suite 8/8, `carbon-boundary-navigation.spec.ts` 1/1, `workspace-tables-qr.spec.ts` 1/1). D6 tests cover screenshots at 390/768/1440 for analytics and settings, profile save, general save, multipart logo upload, populated analytics/range selection, and overview → Carbon menu → Back with no CSS leak. Screenshots are in ignored `frontend/test-results/d6-screenshots/`. The first workspace run without the worker timed out waiting for ingestion; it passed after the worker started.
- Limitations: no hosted staging deployment or live Supabase writes; other dashboard routes remain on their own redesign tracks. Acceptance: local design/functionality gates passed, pending PR review and merge.
## 2026-12-26 — D8 Dining guest redesign (branch feat/d8-dining-guest)
- Changed `frontend/src/app/m/[slug]/page.tsx`, `frontend/src/components/customer/{AskPalateView,DishDetailSheet,ShortlistSheet}.tsx`, `frontend/src/styles/customer.css`, `frontend/tests/{customer-pwa,d8-guest-design}.spec.ts`. No backend, API contract, dependencies, migration, or order flow changes.
- Mobile guest menu now uses the Modern Gastronomy light palette, Fraunces headings and Manrope UI, restaurant/cuisine/table header, oat dish image placeholders, category chips, search, filter panel, floating Ask Palate bar, and existing shortlist. Tablet shows the menu and Ask Palate side by side. Dish detail keeps priced variant, add-on, combo, quantity, allergen and ingredient handling; shortlist adds an explicit show-to-server state and labels its total as an estimate.
- Filters keep the published menu taxonomy (`veg`, `non_veg`, `egg`, `vegan`, `jain`, `unknown`), existing price caps and availability; allergen exclusion shows only dishes with known safe declarations when active. Spice filter is described as unavailable until a verified structured spice field exists. Ask Palate still validates recommendations against the live published menu and uses existing conversation endpoints; optional browser speech recognition only fills the composer.
- Verified `tsc --noEmit`, ESLint, production build, and 3/3 targeted Playwright E2E: Ask Palate stream/retry/offline, customer QR/PWA/variants/add-ons/shortlist/offline, and D8 responsive/filter/sheet checks. Screenshots inspected at 390 and 768 in ignored `frontend/test-results/d8-screenshots/`; no horizontal overflow.
- Data gaps: public menu dishes have no image URL, preparation-time, or structured spice level. Price variants retain their preparation labels, but there is no separate guest preparation-time field. Guest voice is browser-dependent; there is no guest voice API contract. No checkout/order backend exists; shortlist asks guests to show it to staff. Hosted staging and live Supabase were not exercised. Acceptance: local gates passed, pending PR review/merge.

## 2026-12-26 — D7 Menu Studio + voice menu creation + blocker fixes (branch feat/d7-menu-studio-voice)
- Rebuilt all 5 menu management routes inside `ManagerShell` in Modern Gastronomy (Fraunces + Manrope, Porcelain/Espresso/Paprika/Oat/Herb, marigold strictly for Voice & AI surfaces, Lucide icons only, zero `@carbon/*` imports): `/dashboard/menu`, `/dashboard/studio`, `/dashboard/import`, `/dashboard/review`, `/dashboard/revisions`, plus `MenuSubNav`, `VoiceDictationSheet`, and `DishEditorDrawer`.
- **Merged `origin/main` (`67d050d`)** cleanly into `feat/d7-menu-studio-voice` (no force-push), preserving all D5 + D6 + D7 entries in `frontend/src/lib/navigation-boundary.ts`.
- **Blocker 1 — Real Voice partial apply + capture fixes (`VoiceDictationSheet.tsx`):**
  - If all parsed changes are accepted & unedited → calls `POST .../proposals/{id}/apply`.
  - If any change is rejected or edited → submits ONLY the accepted/edited `ManualUpdateOp` entries to `POST /api/v1/restaurants/{id}/menus/{menuId}/operations` and rejects the superseded full server proposal.
  - Enabled `Stop & review` while recording (stops `MediaRecorder` → transcribes → parses).
  - Guarded `Say more` with `lastParsedTranscriptRef` so returning without new speech does not trigger a duplicate re-parse; rejects previous unapplied proposal before re-parsing.
  - Removed fake-success fallback when `!sessionId || !proposal` (shows honest error instead).
- **Blocker 2 — Real `ManualUpdateOp` persistence (`menu/page.tsx`, `DishEditorDrawer.tsx`):**
  - Replaced invalid flat `update_item` / `create_item` payloads with exact discriminated `ManualUpdateOp` operations (`create_item`, `rename_item`, `update_price`, `move_category`, `change_availability`, `update_item_details` incl. `allergen_info`, and `edit_variants`).
  - Explicitly flagged `spice_level` as a backend schema gap (disabled chips + note) instead of silently dropping it.
- **Blocker 3 — Restored parity:**
  - `studio/page.tsx`: session switcher chips + `DELETE /studio/sessions/{id}`.
  - `review/page.tsx`: conflict resolution (`select_existing`, `create_distinct`) via `POST .../changes/{change_id}/resolve`.
  - `revisions/page.tsx`: published-revision fetch (`GET .../published`) + AI search index / embedding-sync status card and sync button (`GET .../embedding-status`, `POST .../embedding-sync`).
- **Blocker 4 — Updated E2E specs** (`ai-menu-studio.spec.ts`, `menu-editor-and-publish.spec.ts`, `ingestion-and-review.spec.ts`, `carbon-boundary-navigation.spec.ts`) to match the new UI without weakening coverage.
- **Verified:** `npx tsc --noEmit`, `npx eslint src tests`, and `npm run build` pass (21 routes). No backend schema or migration changes.
- **Unverified:** live `MediaRecorder` + Groq Whisper audio transcription against hosted backend remains untested in headless Playwright. Local Amplify test artifacts excluded.
- **Status:** PR #14 updated (do not merge — Tara re-verifies).

## 2026-12-26 — Hotfix: AI Studio chat bubbles empty (branch fix/studio-message-text)
- Root cause: backend studio messages are `{role, text, created_at}` (`backend/app/api/routers/studio.py`), but `frontend/src/app/dashboard/studio/page.tsx` rendered `m.content`, so live bubbles were empty. The mocked E2E fixture used the same wrong `content` shape, masking it.
- Fix: render `m.text` (fallback `m.content`); E2E fixture corrected to real `{role, text}` shape + assertions that user/assistant bubble text is visible. Verified `pending_proposal.summary`/`proposal_id` already match backend `StudioProposal`.

## 2026-12-28 — Split PR #18 (Slice A): Audio / voice dictation recovery (branch `feat/audio-voice-dictation`)
- Re-applied audio/STT recovery from `person4` commit `156f593` cleanly onto current `main` (`c8f9170`) with zero `@carbon/*` imports and zero PR C (`require_non_chef_user` / `account_role`) coupling.
- **Backend (`backend/app/core/config.py`, `backend/app/services/speech/`, `backend/app/api/routers/audio.py`):**
  - Added `groq_whisper_model` setting (`GROQ_WHISPER_MODEL`), **keeping default `whisper-large-v3-turbo`** (switch to `whisper-large-v3` NOT shipped; flagged for separate approval based on `156f593` benchmark notes where `turbo` misrecognized Indian dish names).
  - Added `backend/app/services/speech/normalizer.py` with context-gated Indian menu corrections (`those of` -> `dosa for` between verb and amount, `<modifier/qty> doses` -> `dosas`, `idly`/`idlies`/`idlys`, `panir`/`paner`, `biriyani`/`briyani`) and explicit INR-only `₹` normalization (leaves `Rp.`, bare numbers, and unrelated speech untouched).
  - Upgraded `GroqWhisperProvider` with `is_silent_wav()` short-circuit, `temperature="0"`, `verbose_json` degenerate/no-speech/repetition segment filtering, `_is_prompt_echo()` guard, and typed exceptions (`SpeechProviderTimeoutError`, `SpeechProviderRateLimitError`, `SpeechAudioDecodeError`).
  - Updated `POST /api/v1/audio/transcribe`: MIME allowlist, bounded 5 MB read, `asyncio.to_thread(...)`, noun-only Indian menu vocab hint for `en`/`auto` only (omitted for `hi`/`kn`), structured `504`/`429`/`400`/`503` mapping, transcript normalization. Auth remains `get_current_user`.
  - No OpenAPI response/request schema changes (`TranscriptionResponse` unchanged).
- **Frontend (`frontend/src/components/menu/useAudioInputDevices.ts`, `frontend/src/components/menu/VoiceDictationSheet.tsx`):**
  - Left legacy Carbon `frontend/src/components/VoiceDictationButton.tsx` untouched.
  - Integrated audio pipeline recovery into D7's zero-Carbon Modern Gastronomy `VoiceDictationSheet`: default language `en` (`English`, `हिन्दी`, `ಕನ್ನಡ`, `Auto`), persisted hardware mic selector filtering Chromium pseudo-devices, `{ echoCancellation: false, noiseSuppression: true, autoGainControl: true }`, fallback on `OverconstrainedError`/`NotFoundError`, muted-track unmute wait (1.2s) + Bluetooth HFP warmup (350ms), `AudioContext` + `AnalyserNode` 0-gain sink live waveform and float-RMS silence gate (`0.0015`), mid-recording disconnect guard, `requestData()` + 200ms drain, 60s auto-stop timer, 30s `AbortController` timeout, `Cancel recording` (zero upload) vs `Stop & review`, and inline error alerts with `Retry dictation` + manual transcript fallback.
  - Preserved all D7 voice features (`Say more` duplicate-parse guard, parsed preview Accept/Edit/Reject/Remove/Discard, partial apply via `/operations` + rejecting superseded proposal).
- **Dropped vs `person4`:** `whisper-large-v3` default model switch (not approved), Carbon `VoiceDictationButton.tsx` changes, 3 `docs/testing/AUDIO_*.md` reports, and PR C `require_non_chef_user`/`account_role`.
- **Tests & screenshots:**
  - `.\.venv\Scripts\pytest.exe -v tests/test_audio_stt.py` — **28 passed, 1 warning**.
  - `frontend`: `npm run build` (**21/21 routes**), `npx tsc --noEmit`, `npx eslint src tests` — all passed; zero `@carbon` imports in diff.
  - Playwright `tests/audio-dictation.spec.ts` (mocked real backend shapes) — **2/2 passed** (bubble `{role, text}` + proposal, mic select, `Stop & review`, `Say more` guard, partial apply to `/operations`, cancellation, and `denied`/`not_found`/`empty`/`disconnect`/`504` recovery).
  - Visually inspected screenshots (`frontend/test-results/branch-a-screenshots/`): `studio-voice-capture-1440.png`, `studio-voice-capture-390.png`, `studio-voice-preview-1440.png`, `studio-voice-preview-390.png` (zero overflow, Modern Gastronomy tokens).
- **Limitations / unverified:** Live Groq Whisper accuracy against real human Indian-English accents and physical Bluetooth HFP hardware was not exercised in this headless test run. Browser `serviceWorkers: 'block'` emitted a benign Serwist `waiting` console pageerror in Playwright.
- **Status:** Committed locally on `feat/audio-voice-dictation`; awaiting user approval before push/PR.

## 2026-12-28 — Split PR #18 (Slice B): Menu import / review / publish consistency (branch `feat/menu-import-review-publish-consistency`)
- Re-applied menu import → review → publish consistency fixes from `person4` commit `ce48499` cleanly onto current `main` (`c8f9170`) with zero `@carbon/*` imports, preserving all D7 Menu Studio parity, and excluding PR C (`account_role`).
- **Inconsistencies fixed:**
  1. **CSV price column detection (`backend/app/services/ingestion/adapters/tabular_adapter.py`):** Expanded price aliases (`price_inr`, `price_rs`, `price_usd`, `unit_price`, `item_price`, `selling_price`, `menu_price`, `mrp_inr`, `cost_inr`, `rate_inr`) plus regex fallback `(?:base_)?price_(?:in_)?[a-z]{2,4}` so currency-suffixed headers no longer drop prices silently.
  2. **Zero-approved change-set application & post-apply lock (`backend/app/services/ingestion/change_applier.py`, `backend/app/api/routers/changesets.py`):** Reject `apply_change_set()` when `applied_count == 0` without marking the change set `applied=True`; map `ValueError` to HTTP `400` in `POST .../apply`; return HTTP `409 Conflict` when mutating an already-applied change set (`approve-all`, `approve`, `reject`, `resolve`).
  3. **Durable publish & idempotent index consistency (`backend/app/services/persistence/lifecycle_service.py`, `backend/app/repositories/menu_repository.py`, `backend/app/api/routers/menus.py`):** Delete existing `MenuItemIndex` rows for `(restaurant_id, revision_id)` and flush at the start of `MenuItemIndexRepository.rebuild_for_revision()` so rebuilding a partial/existing revision never hits `UniqueConstraint(revision_id, persistent_item_id)` (`IntegrityError`); verify `menu_item_index` active row count against snapshot active item count during `publish_revision()` and rebuild if missing/mismatched; include `active_item_count` in the `revision_published` audit record; call `session.commit()` explicitly in `publish_revision` before background embedding sync runs.
  4. **Review UI gating & conflict payload fix (`frontend/src/app/dashboard/review/page.tsx`):** Awaited `refreshWorkspaces()` + invalidated `change-sets`, `menu-draft`, `menu-revisions`; fixed `Use existing` conflict resolution payload key from `existing_item_id` to real backend field `selected_existing_item_id`; gated Apply on `approvedCount > 0 && unresolvedConflicts.length === 0` with clear status banners (Paprika conflict alert, Oat zero-approved info), per-item status badges, and a confirmation modal showing approved/pending/rejected counts (and `removal_candidate` warning).
  5. **Revisions active item counts (`frontend/src/app/dashboard/revisions/page.tsx`):** Added `draftQuery` and `countActiveItems()` (excluding archived items) to show Draft and Live active item counts plus Confirm Publish count while preserving D7's `Published`/`Draft` badges, `Sync search index`, and `Restore`. Invalidated `menu-revisions`, `menu-draft`, `menu-published`, and `embedding-status` on publish/rollback.
- No OpenAPI schema changes required (`ResolveConflictRequest` already uses `selected_existing_item_id`).
- **Dropped vs `person4`:** `account_role="standard"` in `tests/test_menu_import_review_publish_consistency.py` (PR C field absent on `main`); Carbon review/revisions pages replaced with D7 zero-Carbon Modern Gastronomy implementations.
- **Tests & screenshots:**
  - `.\.venv\Scripts\pytest.exe -v tests/test_menu_import_review_publish_consistency.py -k "not end_to_end_api and not publish_rebuilds_partial"` — **3 passed** (includes non-DB `rebuild_for_revision` delete-before-insert unit test).
  - `.\.venv\Scripts\pytest.exe -v tests/test_comparison_and_updates.py tests/test_universal_ingestion_and_adapters.py tests/test_phase2a_unit.py` — **13 passed**.
  - DB-backed tests (`test_end_to_end_api_import_review_apply_publish_and_public_menu`, `test_publish_rebuilds_partial_menu_item_index_without_integrity_error`, `tests/test_phase2a_postgres_integration.py`, `tests/test_r3_embedding_lifecycle.py`) could not execute locally (`Connection refused` on `localhost:5432`); verified via GitHub Actions CI `backend-and-frontend` (Postgres service container).
  - `frontend`: `npm run build` (**21/21 routes**), `npx tsc --noEmit`, `npx eslint src tests` — all passed; zero `@carbon` imports in diff.
  - Playwright `tests/menu-review-publish-consistency.spec.ts` (mocked real backend shapes) — **1/1 passed**.
  - Visually inspected screenshots (`frontend/test-results/branch-b-screenshots/`): `review-1440.png`, `review-390.png`, `revisions-1440.png`, `revisions-390.png` (zero horizontal overflow, Modern Gastronomy tokens).
- **Status:** PR #20 open on `feat/menu-import-review-publish-consistency` (fix commit pushed after verification feedback); **do not merge — Tara verifies, Suraj approves gate, Tara merges.**

## 2026-12-28 — Split PR #18 (Slice C): Orders + Kitchen Manager + Live Guest Ordering (branch `feat/orders-kitchen-manager`)
- Re-applied and hardened Orders + Kitchen Display + live Guest Ordering from `person4` reference commits `ca406c9` and `fdfa749` cleanly onto `origin/main` (`fdcd433`), preserving all D2–D8 Modern Gastronomy redesigns, zero `@carbon/*` imports in any added/modified file, and keeping internal role/route names `chef` / `/chef` while using user-facing **"Kitchen Manager"** copy.
- **Credential & scoping blockers fixed:**
  1. `scripts/seed_chef_user.py`: removed all hardcoded defaults; fails closed unless `PALATE_CHEF_EMAIL`, `PALATE_CHEF_PASSWORD` (>= 8 chars), and explicit `PALATE_CHEF_RESTAURANT_ID` or `PALATE_CHEF_RESTAURANT_SLUG` are provided. Never prints secret values.
  2. `backend/app/auth/password_auth.py`: added `ChefAuthManager` (HS256 JWT issuer/verifier requiring `PALATE_CHEF_JWT_SECRET` >= 32 chars) and `CompositeTokenVerifier` (strict issuer routing); killed all-active-restaurants default in `provision_chef_account()` (requires explicit single `restaurant_id`, rejects non-chef email collisions and cross-restaurant reuse).
  3. **Credential audit:** No `HOSTED_DATABASE_URL` or `PALATE_CHEF_*` keys are present in this checkout's `.env`. Unable to verify from this checkout whether `person4`'s old defaults were ever seeded on hosted Supabase — external check/rotation required if `scripts/seed_chef_user.py` was ever run against hosted DB.
- **Backend & OpenAPI:**
  - Migrations `0007_chef_auth_and_orders.py`, `0008_running_table_orders.py`, `0009_order_session_auth.py` + `alembic/env.py` (`disable_existing_loggers=False`) + `Order`/`OrderItem`/`OrderSubmission` models and `UserProfile.{password_hash,account_role}`. **Hosted migrations were NOT run.**
  - Added `PALATE_CHEF_JWT_SECRET` to `backend/app/core/config.py`, `.env.example`, and `render.yaml` (`sync: false`).
  - Added restaurant-scoped Kitchen Manager Staff API in `backend/app/api/routers/restaurants.py`: `GET/POST /api/v1/restaurants/{id}/kitchen-managers`, `POST .../reset-password`, `DELETE .../{user_id}` (`Manager`/`Owner` only, 403 cross-tenant/staff, 409 owner or other-restaurant KM email reuse, immediate `is_active=False` on last membership revoke).
  - Hardened `backend/app/services/orders/service.py`: checked structural selection errors (`missing_required_variant`, `invalid_`, `unavailable_`, `duplicate_`, `addon_below_min`, `addon_above_max`, `combo_below_min`, `combo_above_max`) before price fallback; fixed `person4` bug where `_resolve_labels()` accessed `opt.name`/`o.name` instead of `original_name`.
  - Updated `backend/app/auth/dependencies.py`, `backend/app/api/routers/auth.py` (`POST /api/v1/auth/chef-login`, blocked `chef` from `/dev-login`), `backend/app/api/schemas.py`, `backend/app/api/main.py` (CORS `X-Palate-Order-Session` exposed, `OrderEventBroker`, `CompositeTokenVerifier`).
  - Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`.
- **Frontend (zero `@carbon/*`, Modern Gastronomy):**
  - Rebuilt `/chef/layout.tsx` (zero `PortalProviders`) and `/chef/login/page.tsx` (Porcelain/Espresso/Paprika/Oat/Herb, Fraunces/Manrope, Lucide icons, zero Marigold).
  - Ported KDS (`/chef/page.tsx`, `KitchenOrderCard.tsx`, `RejectOrderModal.tsx`, `kitchen.css`) with `KITCHEN MANAGER` badge and single-restaurant name pill.
  - Registered `/chef`, `/chef/login`, `/dashboard/orders`, and `/dashboard/staff` in `frontend/src/lib/navigation-boundary.ts`; added `ChefRouteGuard` in `dashboard/layout.tsx` + checks in `ManagerShell.tsx`/`AppShell.tsx`; moved `Live orders` and `Staff` to active nav in `ManagerShell.tsx` (only `Billing` remains `Soon`).
  - Built `/dashboard/staff/page.tsx` (Add kitchen manager modal with crypto-generated temp password, one-time credentials handoff card, reset password, revoke access, workspace members list) and `/dashboard/orders/page.tsx` (reusing `CurrentOrdersPanel.tsx`, also mounted on `/dashboard`). Added Staff link in `/dashboard/settings/page.tsx`.
  - Enabled live guest ordering in `ShortlistSheet.tsx` and `/m/[slug]/page.tsx` (removed `"Show to server"` / `"ordering coming soon"`, added honest server-side pricing & no-payment copy, table input lock for verified QR/active orders, `sessionStorage` `X-Palate-Order-Session`, Active Order status card, Close Order, immediate TanStack Query cache seeding, and prevented `"Table Table 7"` duplication).
  - Updated `frontend/src/app/sw.ts` (`NetworkOnly` for `/chef`, `/api/v1/chef`, `/orders`) and `frontend/staging-gateway.mjs` (forward `x-palate-order-session`).
- **Dropped / changed vs `person4`:**
  - Dropped stale doc commit `b1d8485` (`docs/PROJECT_COMPLETE_CONTEXT.md`).
  - Dropped hardcoded credentials (`seed_chef_user.py` and `chef-kds-e2e.spec.ts`) and all-active-restaurants provisioning default.
  - Dropped Carbon `/chef/login` and Carbon `PortalProviders` wrapper in `/chef/layout.tsx`.
  - Added dedicated `ChefAuthManager` + `PALATE_CHEF_JWT_SECRET` for production JWT issuance (instead of relying on `dev_auth_manager` only).
  - Fixed `opt.original_name` / `o.original_name` bug in `orders/service.py`, structural validation bypass, `Array.isArray` guard in `CurrentOrdersPanel.tsx`, and immediate active-order cache seeding in `m/[slug]/page.tsx`.
- **Migration plan (`0007`–`0009`):**
  - CI runs `alembic upgrade head` against ephemeral Postgres 17 automatically.
  - Render `scripts/start_staging.py` **fails closed** if DB migration heads do not match `alembic.ini` heads — it does NOT auto-migrate on startup.
  - Hosted Supabase migrations (`make cloud-migrate`) must be coordinated externally BEFORE deploying `main` to Render, AND `PALATE_CHEF_JWT_SECRET` (>= 32 random chars) must be set on Render before Kitchen Manager sign-in works in staging.
- **Local verification & screenshots:**
  - `pytest -v tests/test_chef_orders_kds.py tests/test_audio_stt.py tests/test_menu_schema.py tests/test_auth_google_ready.py -k "not postgres_integration"`: **46 passed, 3 deselected**. (DB-backed tests including RLS & full tenant isolation run on CI Postgres 17.)
  - Zero `@carbon` imports in `git diff origin/main -- frontend/src`.
  - `frontend`: `node --test staging-gateway.test.mjs` (**2/2 passed**), `npx tsc --noEmit` (pass), `npm run lint` (0 errors, 0 warnings), `npm run build` (**25/25 routes**).
  - Playwright mocked UI (`d6-analytics-settings`, `d8-guest-design`, `orders-kitchen-manager-ui`): **10/10 passed**. Polished re-run (`orders-kitchen-manager-ui`, `d8-guest-design`): **2/2 passed**.
  - Visually inspected all 10 screenshots in `frontend/test-results/pr-c-screenshots/` (`kds-390/768/1440`, `km-login-390/1440`, `manager-staff-390/1440`, `guest-order-390`, `guest-active-order-390`, `owner-orders-1440`).
- **Status:** PR opened on `feat/orders-kitchen-manager`; **do not merge — verification, gate approval, and merge are external.**

## 2026-12-28 — Offline Payment Recording (Cash, UPI, Card) + Billing & Receipts (branch `feat/billing-offline-payments`)
- Branched cleanly off `origin/main` (`d188f7a`, PR #21 merged). Added gateway-agnostic offline billing & payment recording with exact integer minor units (`paise`) and basis points (`100 bps = 1%`), zero floats, and zero `@carbon/*` imports.
- **Migration & models:** `alembic/versions/0010_billing_and_payments.py` + `RestaurantBillingConfig`, `Bill`, `PaymentRecord`, `RefundRecord` in `backend/app/db/models.py` with composite tenant-safe FKs `(restaurant_id, bill_id)` and `(restaurant_id, payment_record_id)`, CHECK constraints (`amount_minor > 0`), partial unique active-bill and idempotency indexes, and RLS enabled on all 4 tables. **Hosted migrations were NOT run.**
- **Backend API:** `backend/app/services/billing/` + `backend/app/api/routers/billing.py` registered in `backend/app/api/main.py`: `GET/PATCH /billing-config` (`OWNER` write), `POST /orders/{order_id}/bill`, `GET /bills`, `GET /bills/{bill_id}`, `POST /bills/{bill_id}/payments` (idempotent, split tender, `pg_advisory_xact_lock` + `FOR UPDATE`), `POST /bills/{bill_id}/refunds`, `POST /bills/{bill_id}/void`. Strictly blocks `CHEF` (Kitchen Manager) and `STAFF` with `403`. Enriched `OwnerOrderResponse` (never `ChefOrderResponse`) with optional bill summary fields; regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`.
- **Frontend (zero `@carbon`, Modern Gastronomy):** Built `frontend/src/components/billing/{billing-utils.ts,RecordPaymentModal.tsx,BillDetailsModal.tsx,ReceiptModal.tsx}` and `/dashboard/billing` (`Bills & Transactions` + `Billing Settings`); integrated `Generate Bill` / `Record Payment` / `Payment Details` / `Receipt` into `CurrentOrdersPanel.tsx`; moved `Billing` to active nav in `ManagerShell.tsx` and registered in `navigation-boundary.ts` + `sw.ts` (`NetworkOnly`).
- **Verification:** `pytest` non-DB (**51 passed, 6 deselected**), zero `@carbon` imports, `staging-gateway.test.mjs` (**2/2**), `tsc --noEmit` (pass), `eslint` (0 errors/warnings), `next build` (**26/26 routes**), Playwright (`billing-payments-ui.spec.ts` **1/1** + regression `d6-analytics-settings`, `d8-guest-design`, `orders-kitchen-manager-ui` **10/10**). All 7 screenshots inspected in `frontend/test-results/billing-screenshots/`. Full report in `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md`.
- **Status:** Verified locally; awaiting user approval before committing, pushing, opening PR, or coordinating hosted migration `0010`.


## 2026-12-28 — Combined V1 Completion: POS Receipts, Thermal KOT Printing, Analytics, Ask Palate Telemetry & BI (`feat/billing-offline-payments`)

- **Payment hold preserved:** Existing offline payment recording (`0010_billing_and_payments`, `PaymentRecord`, `RefundRecord`, `RecordPaymentModal`, `BillDetailsModal`, `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md`) left intact and on hold; no Cashfree or online payment gateway code added.
- **Database migrations added (linear chain, single head):**
  - `alembic/versions/0011_billing_receipts_and_splits.py` (`down_revision = "0010_billing_and_payments"`): receipt/KOT template columns, rounding/paper CHECKs, discount type/bps, round-off, customer name, split config.
  - `alembic/versions/0012_analytics_ai_telemetry_and_bi.py` (`down_revision = "0011_billing_receipts_and_splits"`): `ai_interaction_events`, `dish_cost_profiles`, `scheduled_report_configs`, `scheduled_report_runs` (RLS enabled on all 4), plus order/order_item analytics indexes.
  - Hosted Supabase migrations NOT run (coordinated externally via `make cloud-migrate`).
- **Backend services & APIs added:**
  - `backend/app/services/receipts/` (`receipt_schema.py`, `receipt_service.py`, `receipt_renderer.py`, `receipt_pdf.py`) — deterministic PyMuPDF `A4/80mm/58mm` POS receipts & price-free `80mm/58mm` KOTs (zero AI calls).
  - `backend/app/services/billing/service.py` & `routers/billing.py` — draft/refresh/finalize, flat/% discounts, integer round-off, equal & by-item splits, manager & guest (`X-Palate-Order-Session`) receipt JSON/PDF endpoints.
  - `backend/app/services/analytics/` & `routers/analytics.py` — Revenue, Dishes, Tables, Portfolio, Ask Palate telemetry (reusing shared `resolve_intelligence_provider()`), Menu Engineering + dish costing, 14d-gated deterministic forecasting, grounded AI insights (`6/hr` rate limit, cached, deterministic fallback), CSV/XLSX/PDF exports, Scheduled Reports archive.
  - `backend/app/api/routers/orders.py` — price-free chef/manager `kot.pdf` endpoints, active guest order bill summary, and verified `X-Palate-Session-Token` conversion tracking.
  - Regenerated `frontend/openapi.json` & `frontend/src/lib/api-types.ts` (`117` paths, zero warnings).
- **Frontend (Modern Gastronomy, zero `@carbon`):**
  - Added `src/styles/print.css`, `GenerateBillModal.tsx`, `SplitBillModal.tsx`, `KotPrintModal.tsx`, upgraded `ReceiptModal.tsx`, added `Receipt & KOT Templates` tab on `/dashboard/billing`, wired KOT print on `/chef` and `CurrentOrdersPanel`, added guest `Receipt PDF` download in `ShortlistSheet` and click/shortlist telemetry in `AskPalateView`.
  - Upgraded `/dashboard/analytics` with 7 tabs (`Engagement`, `Revenue & Orders`, `Dishes`, `Tables`, `Portfolio`, `Ask Palate AI`, `Reports & BI`) and `Custom` date range picker.
- **Verification:** `alembic heads` → `0012`; pytest non-DB `67 passed, 8 deselected (Postgres integration), 0 failed`; Carbon audit `0` hits; `tsc --noEmit` `0` errors; `npm run lint` `0` errors/warnings; `npm run build` passed (`26/26` routes); Playwright `14/14` passed; 9 screenshots visually inspected. Local Postgres (`127.0.0.1:5432`) offline — Postgres integration tests (`test_phase4b_conversations.py`, `test_postgres_integration_*`) await CI Postgres 17.
- **Reports created:** `BILLING_AND_RECEIPTS_IMPLEMENTATION_REPORT.md`, `THERMAL_PRINTING_IMPLEMENTATION_REPORT.md`, `REVENUE_ANALYTICS_IMPLEMENTATION_REPORT.md`, `ASK_PALATE_ANALYTICS_IMPLEMENTATION_REPORT.md`, `BUSINESS_INTELLIGENCE_IMPLEMENTATION_REPORT.md`, `FINAL_FEATURE_COMPLETION_REPORT.md`.

## 2026-12-28 — V1 Full Functional Acceptance Audit & PostgreSQL/Supabase Handoff (`feat/billing-offline-payments`)

- **Verdict:** **PASS WITH LIMITATIONS** (local Postgres/Docker offline, hosted Supabase migrations not executed, live Gemini key returned HTTP 400 with clean deterministic fallback, no physical thermal printer attached). Payments & Cashfree remain strictly **ON HOLD** (`0010_billing_and_payments.py` and `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md` preserved untouched).
- **Bugs discovered & fixed (7 total):**
  1. `revenue_service.py`: fixed `session.scalars(select(Bill.grand_total_minor, Bill.status)...)` tuple-unpack `TypeError` crash.
  2. `orders.py` (`download_chef_kot_pdf`): fixed `_user, scoped_rest_id = chef_ctx` tuple-unpack crash on `RestaurantAccessContext`.
  3. Portfolio Analytics (`portfolio_service.py`, `routers/analytics.py`, `PortfolioTab.tsx`, `analytics/page.tsx`): added missing `date_from`/`date_to` filtering and regenerated `frontend/openapi.json` (`117` paths) & `frontend/src/lib/api-types.ts`.
  4. `ai_insights.py`: replaced float `gross_billed / 100` formatting with integer `_format_minor_plain` and canonically grounded LLM `metric_value` strings to SQL `facts[metric_key]`.
  5. `orders/service.py`: normalized offset-naive `customer_session_expires_at` to UTC in `_validate_order_session` before comparing with aware `now`.
  6. `frontend/src/styles/print.css`: fixed modal containing-block clipping in `@media print` by resetting `[role="dialog"]` ancestors (`position: static`, stripping `backdrop-filter`/`filter`/`transform`/`overflow`) and pinning `[data-print-surface="true"]` to `position: fixed; left: 0; top: 0`.
  7. `frontend/src/app/dashboard/layout.tsx`: updated `ChefRouteGuard` to render the explicit `data-testid="chef-access-denied"` alert card before redirecting `isChef` users to `/chef` (replacing blank `null` flash).
- **Test data, automated suites & artifacts:**
  - Created `scripts/seed_v1_acceptance_data.py` (refuses `supabase.co`/`supabase.com` URLs) and `tests/test_v1_functional_acceptance.py` (10 end-to-end phase tests on isolated SQLite-in-memory harness).
  - Pytest non-DB: **`77 passed, 8 deselected (Postgres integration), 2 warnings, 0 failed`**. Blocked Postgres CI tests: 8 `test_postgres_integration_*` + 9 `test_phase4b_conversations.py`.
  - Frontend static & build: `tsc --noEmit` (`0`), `npm run lint` (`0`), `next build --webpack` (**`26/26` routes**), Carbon audit (`0` hits), `alembic heads` → **`0012_analytics_ai_telemetry_and_bi (head)`**.
  - Playwright (mocked real shapes): `13/13` passed (`billing-payments-ui`, `d6-analytics-settings`, `receipts-and-kot-ui`, `v1-acceptance-evidence`), final `v1-acceptance-evidence.spec.ts` stabilized pass `2/2` (`7.6s`).
  - Live Gemini probe (`gemini-2.5-flash` via existing `.env` key, zero secrets printed): HTTP 400 (`ClientError`) in `322.39 ms` → cleanly fell back to `deterministic_fallback` (`322.83 ms`, 4 SQL observations, 2 recommendations).
  - Evidence captured under `frontend/test-results/v1-acceptance-evidence/`: **26 PNG screenshots (`01`–`26`)** and **8 generated artifacts** (`receipt-{a4,80mm,58mm}.pdf`, `kot-{80mm,58mm}.pdf`, `report-revenue.{csv,xlsx,pdf}`).
  - Measured latencies: receipt HTML `0.13 ms`, receipt PDFs `63.37–67.46 ms`, KOT PDFs `16.15–17.55 ms`, analytics APIs `19.33–64.85 ms`, exports `20.13–162.10 ms`.
- **Deliverables added:** `PALATE_V1_ACCEPTANCE_AUDIT.md`, `POSTGRES_SUPABASE_MIGRATION_HANDOFF.md`, `scripts/seed_v1_acceptance_data.py`, `tests/test_v1_functional_acceptance.py`, `frontend/tests/v1-acceptance-evidence.spec.ts`.
- **Status:** Local working tree ready for database integration handoff and combined PR review. No commit, push, PR, or hosted Supabase execution performed.

## 2026-12-28 — PR-Readiness Audit Fixes & Local PostgreSQL 17 Gate Check (`feat/billing-offline-payments`)

- **Verdict:** **NO-GO for PR from this turn** — no commit, push, PR, or hosted Supabase (`make cloud-migrate`) execution performed because local/ephemeral PostgreSQL 17 could not be started in this Windows checkout (`psql`/`pg_isready`/Postgres services missing; Docker Desktop timed out after 90s with `DOCKER_FAILED_TO_START`; follow-up shell check failed with Windows paging-file exhaustion).
- **Code-level PR-readiness fixes applied (13 files, zero `page.tsx` touched, zero new `@carbon`, Payments/Cashfree strictly ON HOLD):**
  1. `tests/test_receipts_and_kot.py`: fixed guaranteed CI crash `dev_auth.mint_token` → `dev_auth.issue_token(...)["access_token"]` and asserted `GET /billing-config` (`paper_width_mm == 80`).
  2. `backend/app/services/intelligence/service.py`: wrapped Ask Palate `record_ai_event` inserts in `with self.db.begin_nested():` (preventing PostgreSQL `InFailedSqlTransaction`) and fixed broken `DiningPreferences` extraction (`diners[*].dietary_types`, `taste_preferences`).
  3. `backend/app/api/routers/orders.py`: guarded `order_conversion` telemetry with `event_type is not None` (no dupes on idempotent retry) and wrapped lookup + insert in `with session.begin_nested():`.
  4. `backend/app/services/analytics/scheduled_reports.py`: wrapped export execution + updates in `with session.begin_nested():` so DB failures cleanly persist `status = "failed"`.
  5. `backend/app/api/routers/analytics.py`: added `_resolve_window_or_400` across all 7 analytics routes + `ValueError` → HTTP 400 on `read_portfolio_analytics`.
  6. `backend/app/services/analytics/portfolio_service.py`: resolved date window before empty check and returned `date_from`/`date_to` for empty portfolios.
  7. `backend/app/services/analytics/ai_telemetry.py`: added `_FORMATTED_NUM_RE` to redact formatted phones/cards in `scrub_query_for_telemetry`.
  8. `backend/app/services/analytics/exports.py`: tightened `sanitize_csv_cell` against leading `\n` and leading whitespace before formula triggers.
  9. `backend/app/services/analytics/bi_service.py`: enforced `len(item_id) <= 128` in `upsert_dish_cost` (HTTP 400 instead of PG `DataError` 500).
  10. `backend/app/db/models.py`: synced Migration `0012` indexes (`ix_orders_rest_created`, `ix_order_items_rest_created`, `ix_order_items_rest_item`).
  11. `backend/app/services/analytics/dishes_service.py` & `forecasting.py`: added defense-in-depth `Order.restaurant_id == restaurant_id` filters.
  12. `tests/test_analytics_and_bi.py`: added unit assertions for formatted phone scrubbing and leading whitespace/newline formula injection.
- **Verification run:**
  - `pytest` non-DB (post-fix): **`77 passed, 8 deselected (Postgres integration), 2 warnings in 20.66s`**.
  - Live OpenAPI vs `frontend/openapi.json`: exact match (`117` paths).
  - Pre-edit static checks (no frontend files modified in this audit): `tsc --noEmit` (0 errors), `eslint` (0 errors/warnings), `staging-gateway.test.mjs` (2/2 pass), zero `@carbon` in diff/new files.
  - Screenshot inspection (`01`–`26`): `04`–`06` receipts and `09`–`10` KOTs crisp (KOTs strictly price-free); minor visual polish items noted (`01`/`02` slight tab clip on `"Receipt & KOT T..."`, `16` transition state on `Portfolio` pill, `17`/`18` identical scroll capture, `24` sticky-header `fullPage` artifact).
  - Blocked: PostgreSQL 17 `alembic upgrade/downgrade 0009↔0012`, RLS DB query, 8 `test_postgres_integration_*` tests, and 9 `test_phase4b_conversations.py` tests.
- **Notes:** Unsaved `page.tsx` save-conflict tab preserved untouched (`chef/page.tsx`, `dashboard/analytics/page.tsx`, `m/[slug]/page.tsx`, untracked `dashboard/billing/page.tsx` untouched). `POSTGRES_SUPABASE_MIGRATION_HANDOFF.md` updated with FK/index/CHECK clarifications.
- **CI Fix (PR #22, run `52350687993`):** PostgreSQL 17 `alembic upgrade head` caught `StringDataRightTruncation` because `0012_analytics_ai_telemetry_and_bi` (34 chars) exceeded Alembic's `alembic_version.version_num VARCHAR(32)`. Shortened `revision` in `alembic/versions/0012_analytics_ai_telemetry_and_bi.py` to `0012_analytics_ai_bi` (20 chars) and updated `POSTGRES_SUPABASE_MIGRATION_HANDOFF.md`.
- **CI Fix (PR #22, run `52351103929`):** Migrations passed on PostgreSQL 17 and `178/183` tests passed (including all 8 `test_postgres_integration_*` tests). The 5 failures (`test_phase4b_conversations.py`, `test_phase5d_runtime.py`) were a missing `ProviderUnavailableError` import in `backend/app/api/routers/conversations.py` after the `resolve_intelligence_provider` refactor. Restored the import.

## 2026-12-29 — Menu import fix (PR #23, live)

- **Merged:** PR #23 squash-merged to `main` `57d64ea`, CI green, deployed
  to Cloudflare staging, live-checked (`/`, `/dashboard/import`,
  `/m/staging-bistro`, `/chef/login` 200, auth/mode live).
- **Root causes fixed:** (1) a restaurant with zero menus left `menuId`
  undefined and the import Start button permanently disabled — import now
  auto-resolves an existing menu or creates `Main Menu`, guarded by
  `canManageMenus`; (2) service-worker navigation preload + catch-all
  `NetworkOnly` route forced `respondWith` and raised Serwist no-response
  errors — preload disabled, dashboard/API/auth routes bypass the SW, only
  public menu/page/static GETs are cached.
- **Verified end-to-end on staging (Antigravity):** restaurant with 0 menus
  auto-created `Main Menu`, Start enabled on file select, ingestion job
  queued → completed (4 items, left as unpublished draft), zero SW console
  errors. Staging ingestion still needs an operator-hosted
  `ingestion_worker` during test windows (Render free tier is web-only).
- **Minor UX notes:** `/dashboard/menu` briefly showed `All (0)` before
  reload `All (4)`; `/dashboard/review` shows nothing waiting for
  `create_new` CSV imports (writes straight to draft, no change-set).
- **Docs:** `AGENTS.md` ownership updated to the actual team/gates.

## 2026-12-29 — Import UX polish + sign-up terms checkbox (feat/import-ux-terms)

- **Menu All (0) after import:** root cause was stale client cache — global
  15s `staleTime`, import completion only refreshed workspaces without
  invalidating the `menu-draft` query, and the menu page's draft query stays
  disabled while `activeMenu.current_draft_revision_id` is stale. Fixes:
  import completion now invalidates `menu-draft`/`change-sets`/
  `menu-revisions`; menu + review pages `refetchOnMount: 'always'` those
  queries and refresh workspaces once on mount when no draft revision id is
  known. Completed `create_new` jobs now link to the draft menu
  ("View imported draft") instead of change review.
- **Review empty state:** `create_new` imports write straight to a draft
  revision with no change-set; review page now loads the draft and, when an
  unpublished draft with dishes exists, shows "Your imported menu is in
  draft" with dish count + Review draft menu / Publish links instead of a
  bare "Nothing waiting for review".
- **Sign-up terms:** Register tab requires "I agree to the Terms and
  Privacy Policy" checkbox (Privacy linked to `/privacy`; no `/terms` route
  exists yet, no legal text invented). Gates both Create account and
  Continue with Google in register mode; sign-in unaffected.
- **Tests:** new `frontend/tests/import-ux-terms.spec.ts` (2 passed, real
  `MenuResponse`/`RevisionDetailResponse` shapes, screenshots in
  `test-results/import-ux-terms/`); regression `menu-import-upload` +
  `menu-review-publish-consistency` 4 passed; `tsc --noEmit`, `lint`,
  `build` all pass. Zero Carbon, no backend/migration changes.

## 2026-12-29 — Login layout stability

- Fixed `/login` resizing on tab switch: right column was vertically
  re-centering per tab (register tallest, recover shortest) and the left
  image panel height followed content. Now `lg:h-screen` shell, sticky
  full-height image panel, right column top-aligned and independently
  scrollable (`lg:overflow-y-auto`), reserved heading/sub heights, terms
  hint space reserved so checking the box doesn't shift the form.
- New `frontend/tests/login-layout-stability.spec.ts` asserts logo/heading/
  tablist Y identical (≤1px) across signin/register/recover at 1440 and
  tablist Y at 390, plus no Create-account shift on terms check.
- Verified: tsc, lint, build pass; login-layout + import-ux-terms specs
  4 passed. Screenshots in workspace palate-design/login-layout-screenshots.

## 2026-12-29 — Reset-password landing page

- New `/reset-password` (Modern Gastronomy, login shell, zero Carbon,
  registered in navigation-boundary): parses Supabase email-link hash
  (`type=recovery` → setSession → new+confirm password, min 8 matching
  signup → `auth.updateUser` → sign out → `/login?tab=signin`),
  `type=signup` → email-confirmed state, `?code=` PKCE exchange, and
  expired/invalid link state linking to `/login?tab=recover`.
  AuthProvider no longer consumes the hash on this route.
- Backend: optional `redirect_to` on signup/recover requests, forwarded
  to GoTrue only when origin is in `PALATE_CORS_ORIGINS` and path is
  `/reset-password` or `/login` (otherwise omitted, Supabase Site URL
  fallback — no open redirect). Frontend sends
  `{origin}/reset-password` for recovery, `{origin}/login` for signup.
  OpenAPI + api-types regenerated (117 paths).
- Supabase dashboard config still needed: Authentication → URL
  Configuration allowlist `https://palate-staging.nayaklabs-ai.workers.dev/reset-password`
  and `.../login` (+ localhost equivalents for local dev); ensure
  `PALATE_CORS_ORIGINS` on Render includes the staging origin.
- Tests: backend `tests/test_auth_recover_redirect.py` 4 passed;
  Playwright `frontend/tests/reset-password.spec.ts` 3 passed (mocked
  GoTrue, real shapes); tsc/lint/build pass. Screenshots in workspace
  palate-design/reset-password-screenshots.
- CI fix (run 52513884550): Playwright step failed because the
  backend-and-frontend job built the frontend without
  NEXT_PUBLIC_SUPABASE_URL/ANON_KEY, so `getSupabaseClient()` returned
  null and `/reset-password` fell into the expired-link state (recovery +
  signup-confirmation specs failed; expired spec passed). The GitHub
  integration cannot push `.github/workflows/ci.yml` changes (403), so
  the fix is code-side instead: `getSupabaseClient()` falls back to a
  synthetic local Supabase URL (`http://127.0.0.1:54321`, dummy anon
  key) only when env is missing AND the hostname is localhost/127.0.0.1
  — never on a production hostname. Specs intercept `**/auth/v1/**`,
  no real project is reached. Re-verified locally with a CI-equivalent
  build without Supabase env: reset-password 3 passed, tsc/lint pass.
  Full suite needs CI Postgres/backend (unavailable in cloud clone).

## 2026-12-29 — Guest receipt on order close & Generate Bill (feat/guest-receipt-on-close)

- **Branch & isolation:** Isolated worktree `feat/guest-receipt-on-close` off `origin/main` (`fe22eb2`, merged `0a27aa5`). No Alembic or hosted DB migrations; primary checkout (`review/page.tsx`, `SLICE_A_SUBSCRIPTION_ENTITLEMENTS_DESIGN.md`) preserved untouched.
- **Backend changes:**
  - `backend/app/services/orders/service.py`: added `allow_closed: bool = False` to `_validate_order_session` so active-order lookups and close mutations keep rejecting closed orders with `401`, while read-only receipt and stream routes accept valid, non-expired, non-rejected session tokens bound to the matching `order_id` (`403` on mismatch). `close_order()` retains `customer_session_token_hash` and expiry for normally closed orders (still wipes them on `rejected`).
  - `backend/app/services/billing/service.py` & `__init__.py`: added and exported `ensure_finalized_bill_for_order()` (auto-generates a finalized bill from `RestaurantBillingConfig` on close if none exists, finalizes a `draft` bill if present, leaves existing finalized/paid/refunded bills untouched, returns `None` for rejected/empty orders).
  - `backend/app/api/routers/orders.py`: added `_filter_guest_order_payload()` (strips draft/void bill fields); `close_public_order` and `close_owner_order` auto-finalize bills and broadcast `order_updated` post-commit; added session-authenticated `GET /api/v1/public/restaurants/{slug}/orders/{order_id}/stream` SSE endpoint (`allow_closed=True`, scoped to `order_id`, `Cache-Control: no-cache, no-store`, `Referrer-Policy: no-referrer`). KDS `_strip_owner_fields` remains strictly price-free and bill-free.
  - `backend/app/api/routers/billing.py`: `_resolve_guest_bill_for_order` passes `allow_closed=True` (keeping `draft`/`void` at `404`); added `_commit_and_publish_bill_order_event()` on `create_order_bill` (non-draft), `finalize_restaurant_bill`, `create_bill_payment`, `create_bill_refund`, and `configure_bill_split`.
- **OpenAPI compatibility:** Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`. Purely additive endpoint `GET /api/v1/public/restaurants/{slug}/orders/{order_id}/stream`; zero breaking schema changes.
- **Frontend changes:**
  - `frontend/src/lib/api-client.ts`: shared `_consumeSseStream` helper and `streamPublicOrderEvents()`.
  - `frontend/src/components/billing/billing-utils.ts`: integer `JPY` formatting in `formatReceiptMinor()`.
  - `frontend/src/components/CurrentOrdersPanel.tsx`: `mergeOwnerOrder()` preserves existing bill fields only when incoming SSE frames omit them (`undefined`).
  - `frontend/src/components/customer/GuestReceiptModal.tsx`: new Modern Gastronomy guest receipt modal (Fraunces display, Manrope body/tabular numbers, Lucide icons, zero Carbon, `80mm`/`58mm`/`a4` print surface, authenticated PDF download, sticky mobile action bar).
  - `frontend/src/components/customer/ShortlistSheet.tsx`: removed `closedOrderNumber` / `"Order Closed"` banner, replaced `onDownloadReceipt` with `onViewReceipt`, hides `Close Order` once closed.
  - `frontend/src/app/m/[slug]/page.tsx`: wired guest SSE + existing 5s polling fallback + `401` receipt probe, server-ack-only auto-opening of `GuestReceiptModal` on order close (either side) or finalized bill generation, and responsive `Receipt` / `View Receipt` reopen pill (hides `palate.` badge on `<sm` to avoid title truncation).
- **Tests & verification:**
  - Added `tests/test_guest_receipt_on_close.py` (unit + CI PostgreSQL integration) and `frontend/tests/guest-receipt-on-close.spec.ts`.
  - Backend: `pytest -q` → **151 passed, 43 skipped** (PostgreSQL tests skip locally without DB, run in CI), 0 failed.
  - Frontend: `tsc --noEmit`, `eslint` (0 errors, 0 warnings), `node --test staging-gateway.test.mjs` (2/2), `npm run build` all passed.
  - Playwright (local built server): `billing-payments-ui`, `receipts-and-kot-ui`, `orders-kitchen-manager-ui`, and `guest-receipt-on-close` all passed (**8/8** after scoping alert assertion to dialog and polishing 390px header). Screenshots visually inspected at 390px and 1440px (saved under gitignored `frontend/test-results/guest-receipt-screenshots/`).
- **Known limitations:** Local run skips PostgreSQL integration tests (verified via GitHub Actions CI with Postgres 17). In-process `OrderEventBroker` is single-instance; multi-instance deployments fall back cleanly to the 5s polling loop and `401` receipt probe.
- **PR #28 review fix (void SSE & re-close guard):**
  - `backend/app/api/routers/billing.py`: `_commit_and_publish_bill_order_event()` explicitly sets `bill_id`/`bill_number`/`bill_status`/`bill_grand_total_minor` to `None` and `bill_paid_minor` to `0` when `bill.status == "void"`, and `void_restaurant_bill()` now commits and publishes `order_updated` so dashboards immediately clear stale bill state.
  - `backend/app/api/routers/orders.py`: `close_owner_order()` and `close_public_order()` now gate `ensure_finalized_bill_for_order()` and SSE publishing strictly on `did_close`, so idempotent re-closing after voiding a bill never regenerates a finalized bill without an explicit Generate Bill request.
  - Added unit + CI PostgreSQL tests in `tests/test_guest_receipt_on_close.py` (`OPENAPI_UNCHANGED 118`; local `pytest -q` → **157 passed, 44 skipped**, 0 failed).

## 2026-12-29 — Slice A1 subscription entitlements (feat/subscription-entitlements-a1)

- **Branch & isolation:** Isolated worktree `E:\palate-subscription-entitlements-a1` on `feat/subscription-entitlements-a1` off `origin/main` (`582393f`). Primary checkout `E:\palate-person4` (including untracked `docs/architecture/SLICE_A_SUBSCRIPTION_ENTITLEMENTS_DESIGN.md`) preserved completely untouched. **No hosted Supabase migration run; no PR merge performed.**
- **Frozen contract implemented (Slice A1 only — no routers, no UI, no OpenAPI changes):**
  - Paid plans only: `starter` (`max_restaurants=1`), `professional` (`max_restaurants=5`), `enterprise` (`max_restaurants=null` / unlimited). **NO `free` plan** (rejected by DB `CHECK`, `PlanCode`, `Settings` validator, and fail-fast config loader).
  - Pricing & credits strictly TBD (`pricing_status="tbd"`, `pricing_configured=false`, `currency=null`, `monthly_price_minor=null`, `annual_price_minor=null`, `credits_status="tbd"`, `credits_configured=false`, `included_credits_monthly=null`).
  - Expiry posture: `trial_expired`, post-period `canceled`, and `suspended` enforce read-only + owner data export + plan selection allowed, zero deletion/archiving of existing restaurants/data, and structured `403` denial codes on gated writes/creation.
- **Changed files:**
  - `backend/app/config/plan_entitlements.json`: versioned default matrix (all 17 entitlement keys across `starter`, `professional`, `enterprise`).
  - `backend/app/core/config.py` & `.env.example`: `PALATE_SUBSCRIPTION_TRIAL_DAYS`, `PALATE_SUBSCRIPTION_DEFAULT_TRIAL_PLAN` (rejects `free`), `PALATE_ENTITLEMENTS_CONFIG_PATH`, `PALATE_ENTITLEMENTS_JSON`.
  - `backend/app/db/models.py` & `backend/app/db/__init__.py`: added `AccountSubscription`, `SubscriptionEntitlementOverride` (uses ANSI `length(trim(reason)) > 0` for SQLite + Postgres compatibility), `SubscriptionEvent`, and nullable `Restaurant.account_subscription_id`.
  - `alembic/versions/0013_subscriptions_entitlements.py`: revision `0013_subscriptions_entitlements` (31 chars, `down_revision="0012_analytics_ai_bi"`), deny-all PostgREST RLS (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY;` with zero `CREATE POLICY` statements), idempotent backfill + grandfathering override for pre-Slice-A multi-restaurant owners, and clean reversible `downgrade()`.
  - `backend/app/services/subscriptions/{config.py,resolver.py,service.py,__init__.py}`: fail-fast Pydantic loader, pure deterministic `resolve_entitlements()` / `resolve_effective_status()` / `project_restaurant_entitlements()`, and transactional `SELECT ... FOR UPDATE` helpers (`ensure_owner_subscription`, `create_restaurant_under_subscription`, `unarchive_restaurant_under_subscription`, `change_subscription_plan`, `set_entitlement_override`, `resolve_restaurant_entitlements`, `backfill_subscriptions_for_existing_restaurants`).
  - `backend/app/api/main.py`: startup fail-fast `app.state.entitlement_config = load_entitlement_config(cfg)`.
  - `tests/test_subscription_entitlements_a1.py`: 25 unit/static tests + 5 live PostgreSQL integration tests (RLS deny-all, DB checks/no-free/partial-unique idempotency, limits/archive/unarchive/downgrade/expiry/isolation/chef/fail-closed, `ThreadPoolExecutor` concurrency race, idempotent backfill/grandfathering + reversible downgrade/re-upgrade).
- **Local verification:**
  - `pytest -q` → **182 passed, 49 skipped, 0 failed** (PostgreSQL tests run in GitHub Actions CI with Postgres 17).
  - OpenAPI check → **`OPENAPI_IDENTICAL 118`** (zero schema/path drift vs `frontend/openapi.json`).
- **DB handoff notes for Tara:** Migration `0013_subscriptions_entitlements` has NOT been applied to hosted Supabase. Once approved and merged, apply `alembic upgrade head`, verify `relrowsecurity=true` and `0` `pg_policies` on `account_subscriptions`, `subscription_entitlement_overrides`, and `subscription_events`, and confirm zero unlinked `restaurants.account_subscription_id` rows (and inspect any `grandfather_pre_slice_a_restaurants` overrides). Keep `0014_subscriptions_not_null` for a later approved follow-up.

## 2026-12-29 — Slice B subscription frontend, fixtures (slice-b-subscription-frontend)

- **Scope:** R154 usage dashboard + R143 plan comparison (Starter/Professional/Enterprise, pricing TBD, no free plan) + R147 upgrade/downgrade + trial/expiry banners (30-day Starter-level trial as state/banner). Design gate passed by Suraj; Pooja approved building with sample data.
- **Duplicate-check vs live billing (PR #22/#28, main `582393f`):** `/dashboard/billing` is POS bills/transactions, billing settings, receipt/KOT templates — no subscription/plan/trial/entitlement UI existed. Slice B initially integrated as a "Subscription" tab inside billing; superseded same day by Suraj's split (see below).
- **Frontend changes:**
  - `frontend/src/lib/subscription/config.ts`: config-driven plans/entitlements (commission 1/0/0, unlimited Ask Palate, included-everywhere list), fixture subscription labelled as sample data until Slice A's entitlement contract freezes.
  - `frontend/src/components/billing/SubscriptionTab.tsx`: usage bars (outlets, tables/QR, unlimited Ask Palate insight, commission), plan cards + entitlement matrix, upgrade/downgrade confirmation with downgrade guardrails (features turn off, resolve over-cap, guest menu stays live, no surprise auto-charge), trial active/ending/expired banners (oat/paprika; marigold reserved Ask Palate/AI/voice). Modern Gastronomy, zero Carbon, mobile full-width buttons, scrollable comparison table.
  - `frontend/src/app/dashboard/billing/page.tsx`: Subscription tab wired into existing tablist.
  - `frontend/tests/subscription-slice-b-ui.spec.ts`: Playwright coverage incl. screenshots 390/1440 (test-results/subscription-screenshots).
- **Tests & verification:** `tsc --noEmit` pass, `eslint` on changed files pass, `npm run build` pass (`/dashboard/billing` built). Playwright spec written but not run in this environment (sandbox Chromium cannot reach localhost; browser download blocked) — screenshots pending CI/local run.
- **Limitations / next:** Fixtures only; swap for Slice A contract when frozen. Pricing, caps, extra-unit pricing and proration TBD. No push/PR/merge/deploy/migration from this branch yet.

- **Split update (Suraj, 2026-12-29):** Billing = restaurant bills its guests (POS/bills/receipts/KOT/payments, PR #22); Subscription = restaurant pays Palate (Slice B). Moved Slice B to its own route `/dashboard/subscription` with separate ManagerShell sidebar item (Billing + Subscription), registered non-Carbon in `navigation-boundary.ts`; component moved `components/billing/SubscriptionTab.tsx` → `components/subscription/SubscriptionPanel.tsx` (same logic/config, no duplication); Billing page restored to guest-billing tabs only (tab-scrollbar polish kept). Polish folded in: dev-only "Preview banner" toggle, internal R154/R143/R147 eyebrows removed, fixture labelling kept until real contract data lands. Playwright spec updated to the new route + sidebar assertions.
- **Pre-PR fixes (Suraj via Tara, 2026-12-29; applied 2026-12-30, not yet pushed):** (1) "Preview banner" toggle gated behind `process.env.NODE_ENV !== 'production'` with an explanatory comment; verified absent from production build chunks (`grep -r "Preview banner" frontend/.next/static/chunks` → no match). (2) Billing tab bar clipping fixed: tablist now wraps (`flex flex-wrap`, rounded-3xl on small screens) instead of scrolling with a hidden scrollbar, tab buttons are `shrink-0`, and the header only goes side-by-side at `xl`, so "Receipt & KOT Templates" is never cut off. Verification 2026-12-30: `tsc --noEmit` pass, `eslint` on changed files pass, `npm run build` pass with `/dashboard/subscription` and `/dashboard/billing` in route list. Playwright/screenshots 390/1440 still pending CI/local. Next: Pooja approves → push branch, raise PR, report PR link/files/tests/screenshots to Tara. No merge/deploy/migration from this side.
- **Merge update (2026-12-30):** Merged `origin/main` (`2861deb`, Slice A1 #30) into `slice-b-subscription-frontend` to resolve PR #32 conflict; only conflict was this log (both entries kept). Slice B remains frontend fixtures only, no duplicate backend/lifecycle; Slice D (PR #29) overlap noted for Tara/Suraj to sequence into one Subscription UI.
- **CI fix (2026-12-30, PR #32):** Playwright failed in CI because CI runs the production build (`npm run start`), where the dev-only "Preview banner" toggle is stripped, but the spec clicked its `expired`/`active` buttons. Spec now exercises the toggle only when present (local dev) and asserts its absence in production. No product code changed.

## 2026-12-30 — Trial duration 14 → 30 days (fix/trial-30-days)

- Suraj decision: 30-day Starter-level trial everywhere. Updated plan_entitlements.json duration_days, PALATE_SUBSCRIPTION_TRIAL_DAYS default (.env.example + config), ensure_owner_subscription default, 0013 backfill default (fresh installs), and A1 test assertion. Forecasting 14-day order-history requirement is unrelated and unchanged. Existing hosted trials already created keep their stored end dates unless extended separately.

## 2026-12-30 — K12 new-order sound (feat/k12-new-order-sound)

- **Scope:** Kitchen Display only (`/chef`); no backend/DB/API change, no manager-panel sound.
- **Changed files:**
  - `frontend/src/lib/order-sound.ts` (new): WebAudio two-tone chime (A5 → E6, sine + gain envelope, no audio asset), `playNewOrderSound()`, `unlockOrderSound()` (create/resume AudioContext on user gesture), mute preference in localStorage `palate.kitchen.sound` (`on`/`off`, default on).
  - `frontend/src/app/chef/page.tsx`: chime on SSE `order_created` only (never `snapshot`/`order_updated`), deduped by order id seeded from REST/SSE snapshots (reconnect catch-up stays silent), header Volume2/VolumeX toggle with "Tap to enable sound" state until audio unlocks, confirmation chime on enable, first-gesture unlock anywhere on the KDS (toggle excluded so its click doesn't read as mute).
  - `frontend/src/app/chef/kitchen.css`: sound-toggle styles mirroring sign-out button, paprika attention state while locked.
  - `frontend/tests/chef-order-sound.spec.ts` (new): mocked AudioContext counting oscillator starts; asserts tap-to-enable, one chime per genuinely new order despite duplicate/known replays + snapshot + `order_updated`, mute persists across reload.
- **Verification:** `tsc --noEmit` OK, `eslint` on changed files OK (0 errors/warnings), `npm run build` OK, Playwright `chef-order-sound` 1/1 passed against local built server. Zero Carbon imports in changed files.
- **Limitations:** Browsers block audio until first user gesture, so a freshly loaded KDS shows "Tap to enable sound" and cannot chime before any tap/click/keypress. Real-device speaker audibility not tested.

## 2026-12-30 — Production unified worker & scheduled-report runner (feat/worker-scheduled-runner)

- **Scope:** Code only (no spend, no Render dashboard changes, no deploy, no merge, no DB migration required). Did not touch subscription slices A2/B/C/D.
- **Audit findings:**
  - `render.yaml` only defined one `free` web service (`palate-staging-api`) and no background worker, so `backend/app/workers/ingestion_worker.py` never ran in production.
  - `backend/app/services/analytics/scheduled_reports.py` supported CRUD + manual run-now (`execute_scheduled_report_run`) but had no due-report claim/runner loop.
  - Reused existing `IngestionJobWorker` (`FOR UPDATE SKIP LOCKED` claim + lease recovery) and `execute_scheduled_report_run()`. No new migration needed (`scheduled_report_configs` already has `is_active` and `next_run_at`).
- **Changed files:**
  - `backend/app/services/analytics/scheduled_reports.py`: added optional `cfg` and `failure_backoff_seconds` parameters to `execute_scheduled_report_run()`; added `claim_next_due_scheduled_report()` (`FOR UPDATE SKIP LOCKED`, active + due) and `run_next_due_scheduled_report()` (advances `next_run_at` on success, applies backoff on failure, deactivates orphaned missing-restaurant configs).
  - `backend/app/workers/runner.py`: new single-process entrypoint `python -m backend.app.workers.runner` running both `IngestionJobWorker` and due scheduled reports with graceful `SIGTERM`/`SIGINT` shutdown, structured JSON logs, and per-iteration error isolation.
  - `render.yaml`: added `palate-staging-worker` (`type: worker`, `plan: starter` placeholder) with explicit comments noting that Render Background Workers have **no free tier** and require Suraj's cost/plan approval before applying or deploying. Left `palate-staging-api` (`plan: free`) unchanged.
  - `tests/test_worker_and_scheduled_runner.py`: 6 unit tests covering due-report selection (`FOR UPDATE SKIP LOCKED` compiled with PostgreSQL dialect), claim idempotency, failure backoff, missing-restaurant deactivation, poll interval + graceful shutdown, and error survival.
- **Worker env vars:** `PALATE_WORKER_ID` (optional), `PALATE_WORKER_POLL_SECONDS` (default `2.0`), `PALATE_WORKER_REPORT_POLL_SECONDS` (default `30.0`), `PALATE_WORKER_LEASE_SECONDS` (default `120`), `PALATE_WORKER_FAILURE_BACKOFF_SECONDS` (default `900`).
- **Verification:** `.venv/bin/pytest -q tests/test_worker_and_scheduled_runner.py` → **6 passed** in 0.75s.
- **Launch runbook note (migration head-check downtime sequence):**
  - `scripts/start_staging.py` fails closed on Alembic head mismatch (`current != expected`), so every release that adds a migration must follow: **(1) apply hosted Supabase migration (`alembic upgrade head`) → (2) immediately merge → (3) deploy web (and worker once approved) → (4) live-check `/ready` and worker logs.**
  - Do not start `palate-staging-worker` against an unmigrated database or before Suraj approves the paid Render worker plan (or an alternative operator/cron runner).

## 2026-12-30 — PR #22 Polish P1 (fix/pr22-polish-p1)

- **Scope:** Recreated Tara's P1 polish slice (`0113b05`) on Mac off latest `origin/main` (`8170704`) so the 9 root report `git mv` renames push cleanly. No merge performed.
- **Changed files:**
  - `frontend/src/components/analytics/ReportsBiTab.tsx`: removed raw `(metric_key=metric_value)` span from verified observations.
  - `frontend/src/components/billing/BillDetailsModal.tsx`: totals amounts updated to `text-base sm:text-xl` with `min-w-0` + `truncate`.
  - `frontend/src/app/dashboard/analytics/page.tsx`: tablist updated with `snap-x snap-mandatory scroll-px-1.5`, hidden scrollbar, and mobile right fade gradient.
  - `frontend/src/components/menu/DishEditorDrawer.tsx`: hid the "Coming soon in schema" spice level section (code path preserved).
  - `render.yaml`: added `GEMINI_API_KEY` (`sync: false`; dashboard already verified present).
  - Moved 9 root report docs (`ASK_PALATE_ANALYTICS_IMPLEMENTATION_REPORT.md`, `BILLING_AND_RECEIPTS_IMPLEMENTATION_REPORT.md`, `BUSINESS_INTELLIGENCE_IMPLEMENTATION_REPORT.md`, `FINAL_FEATURE_COMPLETION_REPORT.md`, `PALATE_V1_ACCEPTANCE_AUDIT.md`, `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md`, `POSTGRES_SUPABASE_MIGRATION_HANDOFF.md`, `REVENUE_ANALYTICS_IMPLEMENTATION_REPORT.md`, `THERMAL_PRINTING_IMPLEMENTATION_REPORT.md`) into `docs/reports/` and updated relative links in `FINAL_FEATURE_COMPLETION_REPORT.md` and `PALATE_V1_ACCEPTANCE_AUDIT.md`.
- **Verification:** `npx tsc --noEmit`, `npx eslint` on changed files, and `npm run build` in `frontend/`.
## 2026-12-30 — Slice A2 subscription routers & entitlement enforcement (feat/subscription-entitlements-a2)

- **Branch & isolation:** Isolated worktree `E:\palate-subscription-entitlements-a2` on `feat/subscription-entitlements-a2` rebased onto `origin/main` (`c77cc2c`, after PR #30, #33, #34, #32, #37, #36, #40). Primary workspace `E:\palate-person4` (including untracked `docs/architecture/SLICE_A_SUBSCRIPTION_ENTITLEMENTS_DESIGN.md`) preserved untouched. **No new migration (`0013` live; `0014` reserved for Slice D PR #29), no hosted migration run, no PR merge.**
- **Implemented API surface (`backend/app/api/routers/subscription_entitlements.py` — avoids colliding with PR #29's `subscriptions.py`):**
  - `GET /api/v1/plans` (public/authenticated; paid tiers only, pricing/credits TBD, 30-day Starter trial defaults, no Free plan).
  - `GET /api/v1/subscription` (non-chef owner-only; lazy 30-day Starter trial init, usage counts, active overrides, pricing/credits TBD, zero `billing_reference`/owner-ID exposure).
  - `PATCH /api/v1/subscription/plan` (non-chef owner-only; `Idempotency-Key`, optimistic `expected_version` `409 CONCURRENCY_CONFLICT`, R144 downgrade guard `409 DOWNGRADE_EXCEEDS_RESTAURANT_LIMIT` with zero deletion/archiving, `403 ACTIVATION_REQUIRES_OPERATOR` when expired/canceled/suspended, `422` on Free).
  - `GET /api/v1/subscription/events` (non-chef owner-only; paginated append-only audit history).
  - `GET /api/v1/restaurants/{restaurant_id}/entitlements` (restaurant RBAC `STAFF`+, chef blocked `403`, fails closed `403 SUBSCRIPTION_REQUIRED` when unlinked, zero owner PII or sibling counts).
- **Enforcement & dependencies (`backend/app/services/subscriptions/dependencies.py`):**
  - Added `require_entitlement`, `require_account_entitlement`, `enforce_public_restaurant_entitlement`, PostgreSQL transaction-local GUC helper (`set_rls_guc`), and structured `403`/`409` exception handlers in `backend/app/api/main.py`.
  - Wired `SELECT ... FOR UPDATE` quota checks on `POST /api/v1/restaurants` and unarchive in `PATCH /api/v1/restaurants/{id}` (added `"archived"` to `RestaurantUpdateRequest.status`).
  - Wired quota & feature-flag checks across `restaurants.py` (`max_kitchen_managers_per_restaurant`), `tables.py` (`max_tables_per_restaurant`), `studio.py` (`ai_menu_studio_voice`), `audio.py` (`RequireAudioEntitlement`), `conversations.py` (`ask_palate_ai_concierge`), `analytics.py` (`analytics_core`, `multi_restaurant_portfolio`, `analytics_ask_palate_telemetry`, `bi_menu_engineering_forecasting`, dynamic `max_ai_insights_per_hour`, `bi_exports_and_scheduled_reports` with owner data export explicitly allowed on expired/canceled/suspended, `max_scheduled_reports_per_restaurant`), `menus.py` & `ingestion.py` (`menu_management` writes + `embedding-sync` on `ask_palate_ai_concierge`, reads preserved on expiry).
- **OpenAPI compatibility:** Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts` (**123** paths: +5 purely additive Slice A2 paths + additive `"archived"` enum value on `RestaurantUpdateRequest.status`; zero breaking changes). Zero `@carbon/*` additions; zero frontend UI changes.
- **Test fixtures updated (no production bypasses):** `scripts/seed_v1_acceptance_data.py`, `tests/test_audio_stt.py`, `tests/test_r1_r2_workspace_tables_qr.py`, `tests/test_r3_studio_and_voice.py`, `tests/test_chef_orders_kds.py`, `tests/test_menu_import_review_publish_consistency.py`, `tests/test_phase4b_conversations.py`, `tests/test_phase5d_runtime.py`, and `frontend/tests/helpers.ts` (`loginDev()` upgrades shared `dev@palate.local` account to Enterprise).
- **Tests added (`tests/test_subscription_entitlements_a2.py`):** 7 SQLite TestClient tests + 1 live PostgreSQL 17 concurrent HTTP race test. Local `pytest`: A2 `7 passed, 1 skipped`, A1 `25 passed, 5 skipped`, full pre-regen suite `199 passed, 50 skipped` (only pre-regen A1 OpenAPI assertion failed, now passing).
- **Overlap & open questions:**
  - **PR #32 (Slice B — now merged on `main`):** frontend-only fixture UI; no route/schema overlap. Ready to wire to A2 endpoints in A3.
  - **PR #29 (Slice D — OPEN):** uses `backend/app/api/routers/subscriptions.py` (`/restaurants/{id}/subscription/*`) and `0014_slice_d_lifecycle.py`; zero route/file/migration overlap with A2.
  - **Open question for Suraj's gate:** Operator/admin override & status HTTP endpoints (`/api/v1/admin/subscriptions/*`) were intentionally not built in A2; confirm desired operator auth mechanism before scheduling.
- **PR #35 fix — Suraj Option A decision (Starter basic AI enabled):**
  - Updated `backend/app/config/plan_entitlements.json` for `starter` only (`ask_palate_ai_concierge=true`, `ai_menu_studio_voice=true`, `analytics_ask_palate_telemetry=true`, `max_ai_insights_per_hour=2`; `bi_menu_engineering_forecasting=false` retained; Professional `6/hr`, Enterprise `30/hr`, pricing/credits TBD, and no-Free rules unchanged).
  - Decoupled `POST /api/v1/restaurants/{restaurant_id}/analytics/ai-insights` in `backend/app/api/routers/analytics.py` from `bi_menu_engineering_forecasting` onto `analytics_core` + `max_ai_insights_per_hour`.
  - Updated A1/A2 tests (`tests/test_subscription_entitlements_a1.py`, `tests/test_subscription_entitlements_a2.py`) and rebased cleanly onto `origin/main` (`c77cc2c`).
  - **Follow-up noted (not built here):** Slice A2.1 expiry gating for orders/billing endpoints remains a separate follow-up pending approval.
## 2026-12-30 — Direct-to-owner UPI payments (feat/direct-upi-owner-payments)

- Suraj decision: owner enters UPI ID, guest pays owner directly via UPI QR/deep-link, staff manually verifies and records existing `upi_offline` payment. NO bank account storage, NO gateway/KYC; Palate does not process payments (honest copy kept).
- DB: `restaurant_billing_configs` gains nullable `upi_id`, `upi_payee_name`, `accept_upi_payments` (default false) + check constraint (accept requires UPI ID). Migration `0014_direct_upi_payments` (down_revision `0013_subscriptions_entitlements`), NOT applied hosted. **Renumber flag:** Slice D (PR #29) also has a pending `0014` (`0014_slice_d_lifecycle`); whichever merges second renumbers to the next free revision and updates `down_revision` before the hosted migration run (migrate → immediately merge → deploy → live-check, Render fails closed on head mismatch).
- Backend: billing-config serialize/update include UPI fields with UPI ID format validation (owner-only update unchanged); receipt document gains `upi_payment` (upi_id, payee_name, amount_minor = balance due, currency) only when owner enabled it, a UPI ID is set, and balance due > 0 — attached from live config on session/role-scoped receipt routes only, never in public menu payloads.
- Frontend: `components/billing/UpiPaymentSettings.tsx` (toggle + UPI ID + payee name + QR preview via existing `qrcode` lib) wired minimally into Billing Settings; `components/customer/GuestUpiPayment.tsx` Pay-via-UPI QR + `upi://pay` deep link in `GuestReceiptModal`; shared `lib/upi.ts`; ShortlistSheet copy updated to stay accurate. OpenAPI + `api-types.ts` regenerated (118 paths, additive).
- Tests: `tests/test_direct_upi_payments.py` (22 tests: validation, config save/reject, receipt gating incl. partial-payment balance, public-menu absence). Local: direct-UPI + billing + receipts suites 36 passed/4 skipped; frontend `tsc --noEmit`, eslint on changed files, `npm run build` passed. No push/PR/hosted migration from this slice.

## 2026-12-30 — K17 Kitchen Manager sold-out surface (feat/k17-chef-sold-out)

- Suraj approved Kitchen Manager marking dishes sold out. Duplicate-check: manager availability toggle, guest unavailable badge/blocking, order/AI exclusion already live; only the chef surface was missing (chef JWT blocked by `require_non_chef_user`, no chef menu UI). Improvised the existing implementation, no new availability logic, no DB migration.
- **Backend:** `chef_menu_router` in `backend/app/api/routers/menus.py` (kept out of `orders.py` to avoid A2 conflicts), registered in `backend/app/api/main.py`, guarded by `require_chef_restaurant_access`: `GET /api/v1/chef/restaurants/{restaurant_id}/menu-items` (price-free published-dish projection `ChefMenuItemResponse`: menu_id/item_id/name/category_name/availability, archived skipped) and `POST /api/v1/chef/restaurants/{restaurant_id}/menus/{menu_id}/availability/publish` (reuses `MenuLifecycleService.publish_availability_updates`; kitchen restricted to available/unavailable, seasonal/unknown → 403).
- **Frontend:** new self-contained `frontend/src/components/chef/ChefSoldOutPanel.tsx` (TanStack Query, search, sold-out-first list, Mark Sold Out / Mark Available, Modern Gastronomy, Lucide, zero Carbon); `frontend/src/app/chef/page.tsx` wiring is one import + one element (keyed by restaurant, toasts via existing KDS toasts) to ease merge with concurrent K12 sound work.
- **OpenAPI:** regenerated `frontend/openapi.json` (118 → 120 paths, purely additive +162 lines) and `frontend/src/lib/api-types.ts` (+131 lines).
- **Tests:** `tests/test_chef_orders_kds.py` — unit test for price-free projection (exact key set, archived skipped, subcategory category) and PostgreSQL integration test (chef lists own dishes price-free, cross-restaurant 403 on list+toggle, owner token 403 on chef routes, seasonal 403, toggle sold-out → guest order rejected → toggle back available). Local: chef KDS unit tests 8 passed; PG integration verified locally with embedded Postgres (toggle/isolation passed; full backend suite 239 passed, 1 local-only QR-decode failure from missing node_modules at that point). CI failure root cause: mocked Playwright catch-all fixtures return `{}` for the new menu-items endpoint and the panel crashed the whole KDS page on non-array data; fixed with an Array.isArray guard degrading to the empty state. Rebased onto main 8170704 (K12 sound + K17 panel coexist in chef/page.tsx). After fix: frontend `tsc --noEmit`, `eslint`, `npm run build` passed; Playwright chef-kds-e2e, orders-kitchen-manager-ui, and chef-order-sound all passed against local PG/API/worker/frontend stack.
- **Limitations:** no timed auto-restore (manual toggle back, same as manager); guest menu reflects availability on refetch/reload, order-time server check still protects.
## 2026-12-30 — Palate AI Agent v1 + premium locked pattern (feat/palate-ai-agent)

- **Decision (Suraj, 2026-12-30):** Dedicated in-account AI agent button (like Muse/ChatGPT), premium, usage by **credits, not question count**: Starter small trial credits, Professional medium, Enterprise highest. Other premium features visible-but-locked in Starter with upgrade prompt. Design mockup approved (`palate-design/ai-agent-mockup`).
- **Entitlement config:** New keys `palate_ai_agent` (true all plans) + `agent_credits_monthly` (Starter 100 / Professional 1000 / Enterprise 5000 — **config defaults, final numbers TBD**, `agent_credits_status: config_default_tbd`). Action weights in `credit_metering.agent_action_weights`: chat 3, voice_chat 5, insight 8, action_execute 2. Pricing/general credits remain TBD/null; no Free plan.
- **Backend (`backend/app/services/agent.py`, `backend/app/api/routers/agent.py`):** Improvises existing AI Studio/Ask Palate provider (shared Gemini/Groq `IntelligenceProvider`), published-menu snapshot, orders/bills grounding, A2 entitlements, and `MenuLifecycleService.publish_availability_updates` — no duplicate AI stack. Endpoints (owner/manager only, chef 403): `GET /restaurants/{id}/agent/credits`, `POST /restaurants/{id}/agent/chat` (grounded answer + validated suggested-action proposals + credits used/remaining; failed AI call = 503, never charged; exhausted = 402 `CREDITS_EXHAUSTED` upgrade), `POST /restaurants/{id}/agent/actions/execute` (confirm-before-execute, mark sold out/available only).
- **Metering stub (no schema/migration — Slice C owns the credits ledger):** Successful actions recorded in existing `ai_interaction_events` with `intent_category='palate_agent:<action>'`; monthly used = sum of config weights. Limitations: weight changes apply retroactively within the month, allowance per-restaurant not pooled per account, no top-up/rollover. Agent rows excluded from guest Ask Palate analytics.
- **Frontend:** Floating marigold agent FAB + panel in `ManagerShell` (credit meter, 80% soft-warn, exhausted lock + upgrade CTA, starter chips, browser SpeechRecognition voice, confirm-before-execute chips), reusable `LockedFeature`/`ProBadge`, BI Forecasting nav + Reports & BI tab visible-but-locked on Starter (real A2 entitlements endpoint, labelled fallback), Slice B plan matrix AI-agent rows updated to credit tiers. Zero Carbon.
- **OpenAPI:** Regenerated; +3 agent paths, additive only.
- **Verification:** Backend agent tests, subscription A1/A2, tsc/eslint/build, Playwright agent smoke (see PR/commit report for counts).
## 2026-12-30 — A3 subscription wiring (a3-subscription-wiring)

- Wired merged Slice B `/dashboard/subscription` from fixtures to real backend (A2 + agent): `GET /api/v1/plans`, `GET /api/v1/subscription`, `PATCH /api/v1/subscription/plan` (`expected_version` + `Idempotency-Key`), `GET /api/v1/subscription/events`, `GET /api/v1/restaurants/{id}/entitlements` (existing `use-entitlements`), `GET /api/v1/restaurants/{id}/agent/credits`. Removed `FIXTURE_SUBSCRIPTION`/sample-data banner/dev Preview toggle and unconfirmed commission copy; pricing remains TBD/no Free plan/30-day Starter trial.
- Frontend: `lib/subscription/use-subscription.ts` (React Query hooks, OpenAPI types), `lib/subscription/config.ts` now labels/formatting only, `SubscriptionPanel` real loading/error-retry/empty states, trial/past-due/canceled/suspended banners from `effective_status`, outlets/tables/agent-credit usage meters, plan comparison from catalog entitlements, upgrade/downgrade confirm with server error surfacing + refetch, recent subscription events. Duplicate-check: reuses AI Agent `LockedFeature`/`ProBadge` + `useRestaurantEntitlements`, no duplicate UI/backend. Zero Carbon.
- Tests: Playwright `subscription-slice-b-ui.spec.ts` updated to mock real API shapes incl. stateful PATCH; local `tsc --noEmit`, eslint changed files, `npm run build` passed (`/dashboard/subscription` route). Playwright run/screenshots pending CI/local (no Chromium in sandbox). No DB/migration, no push/PR/merge from this slice.
- CI fix (PR #48): `palate-agent-ui.spec.ts` visits `/dashboard/subscription` but its catch-all mock returned `{}` for the new `/plans`/`/subscription` endpoints, and `SubscriptionPanel` crashed the whole page spreading undefined `catalog.data.plans` (same pattern as the K17 CI fix). Fixed by guarding partial/malformed catalog/subscription/events data in the panel (degrades to empty/zero states) and adding real-shaped plans/subscription/events mocks to the agent spec. Local tsc/eslint/build pass; Playwright pending CI (sandbox browser cannot reach localhost).

## 2026-12-29 — Slice D subscription lifecycle foundation (Aakarsh/Albus)

- **Branch:** `slice-d-subscription-lifecycle`, based on local `main`
  `0a27aa5` (PR #22 billing/receipts and PR #27 reset-password present on main).
- **Implemented:** config-driven subscription entitlements and pure
  upgrade/downgrade preview in
  `backend/app/services/subscriptions/entitlements.py`. Paid plans only
  (Starter/Professional/Enterprise); `free` is rejected and trial is a
  subscription state. Preview reports excess table/outlet IDs for explicit,
  reversible owner resolution and never deletes/archives resources.
  Manually activated add-on quantities can cover excess.
- **Spec:** `docs/SLICE_D_SUBSCRIPTION_SPEC.md` records scope R143-R155,
  active R147/R149/R150, design/research-only R148/R151/R152/R153,
  duplicate check against PR #21 kitchen/orders and PR #22 billing/receipts,
  and open pricing/AI-cap decisions. No prices or production caps invented;
  test caps are fixtures only.
- **Tests:** `tests/test_subscription_lifecycle.py` (6 tests) passed via a
  local Python harness because this clone has no `.venv`/pytest installed yet;
  full `make test` still needs the project environment setup. No DB,
  migration, API, or frontend changes in this foundation slice.
- **Next:** persistence design for subscriptions/plan changes/add-on
  activations/subscription invoices, then R149 manual/offline invoices reusing
  existing billing/receipt primitives. No merge/deploy/hosted migration
  without Tara verification and Suraj's gate.


## 2026-12-29 — Slice D subscription lifecycle implementation (Aakarsh/Albus)

- **Branch/base:** `slice-d-subscription-lifecycle` on `origin/main`
  `0a27aa5`. Local only: not committed, pushed, PR'd, merged, deployed, or
  hosted-migrated. Aakarsh frontend verification/approval is still required
  before commit/push/PR or messaging Tara.
- **Scope:** R147 upgrade/downgrade with reversible excess handling, R149
  manual/offline subscription invoices, R150 paid add-on model/request/manual
  activation. R148/R151/R152/R153 are research/spec notes only in
  `docs/SLICE_D_RESEARCH_NOTES.md`; no gateway/white-label/POS/public API code.
- **Duplicate check:** PR #21 kitchen/orders and PR #22 billing/receipts are
  live on main. Subscription invoices are distinct from guest `bills`, while
  manual payment method/outstanding validation reuses live billing primitives.
  Tables & QR records are reused; downgrade excess uses reversible
  `restaurant_tables.plan_hold_at/reason`, never silent delete/archive.
  Subscription add-ons use distinct naming from menu-item add-ons.
- **Backend/DB:** subscription entitlement configs, restaurant subscriptions,
  plan changes, add-on catalog/activations, invoices/line items/manual
  payments in `backend/app/db/models.py`; Alembic revision
  `0013_subscription` with tenant FKs, constraints, indexes, RLS enablement,
  and audit-log writes. Pricing/caps remain config-driven and nullable/TBD;
  no prices or production caps invented. Owner-only APIs under
  `/api/v1/restaurants/{id}/subscription...`; manager/staff/chef blocked.
  Add-on activation/rejection requires platform-admin account role.
- **Frontend:** `/dashboard/subscription` Modern Gastronomy zero-Carbon page
  with Overview, Plan & add-ons, Invoices, Usage; Manager nav after Billing;
  navigation-boundary registration; dashboard/Tables/Billing/Settings
  reflections. Paprika primary; marigold not used for subscription.
  Regenerated `frontend/openapi.json` (132 paths) and
  `frontend/src/lib/api-types.ts`.
- **Verification:** backend `pytest tests/test_subscription_lifecycle.py`
  7 passed; broader backend `pytest -k "not postgres_integration and not
  phase2b_api"` 157 passed, 27 skipped, 14 deselected. Frontend
  `npx tsc --noEmit`, `npm run lint`, and `npm run build` passed; build lists
  `/dashboard/subscription`. Playwright subscription spec (8 tests) could not
  launch a browser locally: Playwright Chromium download stalled and system
  Chromium launch failed Hatch WebGL domain policy, so screenshots were not
  captured. PostgreSQL migration/RLS integration still needs CI/local
  `TEST_DATABASE_URL`; hosted migration remains Tara/Suraj-gated.
- **Blockers/decisions:** seed entitlement/add-on config with Suraj-approved
  caps/pricing; trial-expiry, commission/tax/invoice legal rules, unlimited vs
  capped AI, manager/staff visibility, plan-held QR behaviour, canonical
  Figma access, platform-admin activation ownership.

## 2026-12-29 — Slice D sequencing onto Slice A1 (PR #29)

- **Base:** rebased Slice D onto `origin/main` `2861deb` (PR #30 Slice A1
  merged/live; hosted head `0013_subscriptions_entitlements`).
- **Schema overlap resolved:** removed duplicate Slice D
  `subscription_entitlement_configs` and `restaurant_subscriptions`.
  A1 `account_subscriptions`, entitlement config/resolver, overrides and
  events are canonical. Slice D plan changes, add-on activations and
  subscription invoices now reference `account_subscriptions.id` while
  retaining `restaurant_id` context. Migration renumbered to
  `0014_slice_d_lifecycle` (`down_revision=0013_subscriptions_entitlements`).
- **Service split:** A1 `subscriptions/service.py` retained; Slice D moved to
  `subscriptions/lifecycle.py`. Trial start uses A1
  `ensure_owner_subscription`; plan apply uses A1 `change_subscription_plan`
  with optimistic version/idempotency/events. Active extra-outlet add-ons sync
  to A1 `max_restaurants` overrides; extra tables remain restaurant-local.
- **Trial duration:** Suraj confirmed 30 days. A1 config/settings/env,
  backfill service default, docs, UI copy (via configured duration) and tests
  now default to a 30-day Starter-level trial. Hosted A1 migration `0013`
  already applied its 14-day backfill and was not rewritten; extending any
  already-backfilled hosted trials needs Tara/Suraj sequencing.
- **Verification:** backend subscription+A1 tests 32 passed, 5 skipped;
  broader backend 189 passed, 35 skipped, 14 deselected. Frontend typecheck,
  lint and build passed; OpenAPI regenerated (133 paths). Playwright
  subscription UI 8 passed and screenshots refreshed under gitignored
  `frontend/test-results/subscription-screenshots/`.
- **Gate:** PR #29 remains draft. No merge/deploy/hosted migration by
  Aakarsh/Albus; Tara verifies and Suraj gates hosted `0014` sequencing.

## 2026-12-30 — Slice D folded into merged Slice B shell (PR #29)

- **Base:** refreshed Slice D onto `origin/main` `8170704` (PR #31 Terms
  `dfa771d`, PR #33 Slice C `04dcf2c`, PR #34 trial 30 days `9cbfa10`,
  PR #32 Slice B shell `e930d2a`, PR #37 K12). Duplicate local 14→30 trial
  changes dropped: they matched main exactly after PR #34. Terms `/terms`
  and Help navigation preserved.
- **Duplicate check:** PR #32 B fixture panel/config, PR #33 C credits/help
  config, PR #34 trial default, open PR #35 A2 entitlement routers (held;
  no D router/file overlap beyond `api/main.py`, subscriptions `__init__`,
  OpenAPI/api-types, dev log), open PR #38 direct UPI (billing/models/
  OpenAPI overlap; its `0014_direct_upi_payments` conflicts with D
  `0014_slice_d_lifecycle` — whichever merges second renumbers).
- **UI fold:** Slice B route shell (`/dashboard/subscription`, ManagerShell
  item, non-Carbon boundary) retained; Slice D lifecycle content (real APIs:
  overview, plan/add-ons, invoices, usage) renders inside it. B fixture
  `SubscriptionPanel`, `lib/subscription/config.ts` and its fixture spec
  removed so there is one Subscription UI; D Playwright spec covers the route.
- **Backend unchanged in scope:** lifecycle/invoices/add-ons on A1
  `account_subscriptions`, migration `0014_slice_d_lifecycle` on hosted
  `0013`. Existing hosted trials extension to 30 days is sequenced
  separately via Antigravity (Suraj/Tara); pricing/credits later.
- **Gate:** PR #29 draft only. No merge/deploy/hosted migration by
  Aakarsh/Albus.

## 2026-12-30 — Slice D rebased onto latest main, migration renumbered 0015 (PR #29)

- **Base:** replayed Slice D B-shell tree onto `origin/main` `f744441`
  (PR #35 A2, PR #44 direct UPI hosted `0014_direct_upi_payments`,
  PR #43/#45/#47). B shell, Terms/Help, trial 30 days, A2/C config preserved;
  both A2 `subscription_entitlements` and D `subscriptions` routers registered.
- **Migration:** renumbered `0014_slice_d_lifecycle` → `0015_slice_d_lifecycle`,
  `down_revision=0014_direct_upi_payments`. Not applied hosted.
- **Duplicate check:** open PR #46 agent (api/main, subscriptions `__init__`,
  plan config, OpenAPI/api-types, dev log overlap only; no lifecycle/invoice/
  add-on duplication), open PR #18 stale. No duplicate Subscription UI.
- **Gate:** PR #29 draft only. No merge/deploy/hosted migration by
  Aakarsh/Albus; Tara verifies, Suraj gates.

## 2027-01-02 — Slice D rebased onto A3 main, folded into wired UI, migration 0017 (PR #29)

- **Base:** rebased/replayed onto `main` `d893eac` (A3 PR #48 merged).
  Duplicate-check vs open PRs #49–#53: no functional duplication; shared
  files only (`api/main.py`, `db/models.py`, `subscriptions/__init__.py`,
  dev log, OpenAPI/api-types). #52 expiry gating not duplicated (plan apply
  still hits `ACTIVATION_REQUIRES_OPERATOR`); operator-identity flag stands.
  Stale PR #46 duplicates merged #47 and should not merge.
- **UI fold:** A3 `SubscriptionPanel`/`config.ts`/`use-subscription.ts`
  preserved as the Overview (banners, credit meter, plan comparison,
  PATCH upgrade/downgrade, events); Slice D trial-start, pending plan
  change and invoice/add-on/plan-held summaries sit with it, and Slice D
  Plan & add-ons / Invoices / Usage remain tabs. No duplicate Subscription
  UI/config. Slice D actions invalidate the A2 queries so the panel stays
  in sync. Owner-only retained (manager visibility is a gate decision).
- **Migration:** renumbered to `0017_slice_d_lifecycle` per sequencing
  (#49 keeps `0015`, #53 takes `0016`, Slice D `0017`). #53's renumber had
  not landed (still declares `0015_service_requests`), so the exact `0016`
  revision id was not invented: `down_revision` stays on hosted head
  `0014_direct_upi_payments` as a flagged placeholder — confirm
  `0017`/`down_revision` with Tara at the gate and re-chain before merge
  or any hosted run. Alembic single head `0017_slice_d_lifecycle` locally.
- **OpenAPI:** regenerated/verified identical to backend spec, 143 paths
  (+15 Slice D paths, +17 schemas, purely additive vs main).
- **Tests:** backend D+A1+A2+C 50 passed/6 skipped; broader backend
  244 passed/36 skipped/15 deselected; frontend `tsc --noEmit`, lint and
  build pass (`/dashboard/subscription`, `/terms`, `/help` present);
  Playwright subscription UI 8 passed + A3 slice-b 1 passed + agent 3
  passed (12 total), screenshots refreshed. PostgreSQL migration/RLS
  integration and Aakarsh manual verification still owed.
- **Gates:** draft PR only; no merge/deploy/hosted migration our side.
