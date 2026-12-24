# Palate — System Architecture

> **Baseline Provenance:** Documents the actual codebase on branch `feature/palate-dashboard-visual-redesign` (`d092810` + uncommitted Iteration 2 dashboard visual redesign), alongside explicit notes where upstream `origin/main` (`67717d5`) differs.

---

## 1. High-Level Platform Architecture

Palate is a multi-tenant restaurant menu management and intelligent digital dining platform separated into two isolated frontend experiences served over a shared FastAPI v1 backend and PostgreSQL database.

```mermaid
flowchart TD
  subgraph Clients["Client Surfaces"]
    Owner["Restaurant Operator (Owner / Manager / Staff)"]
    Guest["Diner Mobile Browser / Installed PWA"]
  end

  subgraph Edge["Frontend & Edge — Cloudflare Workers + OpenNext 1.21.0"]
    GW["staging-gateway.mjs (Origin Check, Cookie Strip, Proxy Token Inject)"]
    Dash["Dashboard Portal (/dashboard/*, /login, /reset-password)"]
    PWA["Customer Menu PWA (/m/[slug], Serwist /sw.js)"]
  end

  subgraph Backend["API & Worker Tier"]
    API["FastAPI v1 Server (Render Free — scripts/start_staging.py)"]
    Worker["Ingestion & Embedding Worker (Operator-Hosted CLI Loop)"]
  end

  subgraph Data["Supabase Managed Data Plane (Mumbai ap-south-1)"]
    PG["PostgreSQL 17 (16 Tables, RLS Deny-All, JSONB Snapshots)"]
    Auth["Supabase Auth (GoTrue, JWKS RS256/ES256, Google OAuth)"]
    Store["Supabase Storage (Private Bucket: menu-uploads)"]
  end

  subgraph AI["External AI Providers"]
    Gemini["Google Gemini 2.5 Flash (Vision, Chat, Fallback)"]
    GeminiEmb["Gemini Embeddings (gemini-embedding-001, 3072-dim)"]
    Groq["Groq LLM (openai/gpt-oss-20b)"]
    Whisper["Groq Whisper STT (whisper-large-v3-turbo)"]
  end

  Owner -->|"HTTPS"| GW
  Guest -->|"HTTPS"| GW
  GW -->|"UI Routes"| Dash
  GW -->|"UI Routes"| PWA
  GW -->|"/api/* + X-Palate-Staging-Proxy-Token"| API
  Dash -.->|"OAuth / Password Auth"| Auth
  API -->|"JWKS Verify / Auth Client"| Auth
  API -->|"SQLAlchemy 2.0 + Psycopg 3"| PG
  API -->|"Private Tenant Keys"| Store
  Worker -->|"FOR UPDATE SKIP LOCKED"| PG
  Worker -->|"Fetch Source Files"| Store
  API --> Gemini
  API --> GeminiEmb
  API --> Groq
  API --> Whisper
  Worker --> Gemini
  Worker --> GeminiEmb
```

---

## 2. Frontend Architecture (`frontend/`)

### 2.1 Technology Stack & Versions
| Layer | Package / Tool | Version | Purpose |
|---|---|---|---|
| Framework | `next` (App Router, `--webpack`) | `16.5.1` | Routing, SSR/SSG, build pipeline (webpack used for Serwist compatibility) |
| Runtime | `react` / `react-dom` | `19.3.1` | UI rendering |
| Language | `typescript` | `^5` | Strict mode type safety |
| Server State | `@tanstack/react-query` | `^5.108.7` | Caching (`staleTime: 15_000`, `retry: 1`), query invalidation |
| Forms & Validation | `react-hook-form` / `zod` | `^7.93.0` / `^4.6.7` | Dashboard forms and schema validation |
| Dashboard UI | `@carbon/react` / `@carbon/icons-react` / `sass` | `^1.122.1` / `^11.93.0` / `^1.108.2` | Data tables, modals, tabs, structured lists |
| Icons (Redesign & PWA) | `lucide-react` | `^1.89.0` | Crisp UI icons |
| Customer PWA UI | `tailwindcss` / `framer-motion` | `^4.3.5` / `^15.0.2` | Mobile-first diner menu & bottom sheets |
| Offline PWA | `@serwist/next` / `serwist` | `^9.6.0` | Service worker generation (`/sw.js`) & runtime caching |
| Auth Client | `@supabase/supabase-js` | `^2.120.0` | Supabase session hydration & token refresh |
| QR Preview | `qrcode` | `^1.5.4` | Client-side QR live preview rendering |
| API Codegen | `openapi-typescript` | `^7.13.0` | Generates `src/lib/api-types.ts` from `openapi.json` (84 ops) |
| Edge Hosting | `@opennextjs/cloudflare` / `wrangler` | `1.21.0` / `4.173.1` | Workers deployment bundle |
| E2E Testing | `@playwright/test` | `^1.65.2` | Cross-journey browser automation |

### 2.2 Provider & CSS Isolation
- **`src/app/layout.tsx`** loads `Space_Grotesk` (`--font-space-grotesk`, weights 400–700), sets PWA manifest/viewport metadata, and mounts **only** `<QueryProvider>`. Neither Carbon CSS nor `AuthProvider` is loaded globally.
- **Portal Routes** (`/login`, `/reset-password`, `/dashboard/*`) wrap children in `PortalProviders.tsx` (`@carbon/styles/css/styles.css`, `globals.scss`, `palate-glass.scss` [redesign branch], `PalateThemeProvider`, `ToastProvider`, `AuthProvider`).
- **Customer Menu PWA** (`/m/[slug]`) uses only Tailwind CSS v4, `customer.css`, Framer Motion, and Lucide — **zero Carbon CSS and zero `AuthProvider`**, keeping mobile bundle weight low and preventing dashboard styles from leaking onto public menus.

### 2.3 Route Inventory (16 App Routes)
- **Root & Auth:** `/` (client redirect), `/login`, `/reset-password` (added in Step 2 `d092810`).
- **Dashboard Portal (`/dashboard/*` via `AppShell.tsx`):**
  - `/dashboard` (Overview — 7 KPIs, Quick Actions, Recent Menu Activity)
  - `/dashboard/restaurants` (Multi-restaurant portfolio & creation)
  - `/dashboard/profile` (Branding, logo/cover upload, contact, cuisine tags, hours)
  - `/dashboard/studio` (AI Menu Studio + voice dictation + file/camera attach)
  - `/dashboard/import` (Multi-format upload, mode selector, column-mapping resume)
  - `/dashboard/menu` (Universal Menu Editor, 5-tab modal, bulk & scoped live availability)
  - `/dashboard/review` (Side-by-side change-set diff review & conflict resolution)
  - `/dashboard/revisions` (Draft vs. Live timeline, publish & rollback)
  - `/dashboard/tables` (Individual/bulk table CRUD, immutable `public_code`, archive/restore)
  - `/dashboard/qr` (General & per-table QR customization, contrast check, PNG/SVG/ZIP/PDF)
  - `/dashboard/analytics` (QR engagement summary, daily trend chart, table attribution)
  - `/dashboard/settings` (Owner-only settings & membership role/removal management)
- **Public Customer PWA:** `/m/[slug]` (dynamic QR params `?menu=`, `?t=`, `?table=`).

### 2.4 Dashboard Theme Divergence (`origin/main` vs. Redesign Branch)
- **`origin/main` (`67717d5`):** Standard IBM Carbon theme (`g10` light default, `g90` dark toggle).
- **Local Branch (`feature/palate-dashboard-visual-redesign`, uncommitted Iteration 2):** Scoped high-contrast charcoal/black palette inside `.palate-portal` (`#0D0D0D` background, `#141414` docked sidebar, `#1C1C1C` cards, `#262626` elevated, `#383838` borders, Palate Orange `#FF954F`, Yellow `#FFC76E`, Space Grotesk typography, balanced 4+3 KPI grid, custom SVG analytics chart & attribution bars, warm-white `#FAF8F5` light theme fallback).

### 2.5 Serwist Offline PWA Strategy (`frontend/src/app/sw.ts`)
- Registered only in production builds (`disable: process.env.NODE_ENV === 'development'`), `skipWaiting: true`, `clientsClaim: true`, `navigationPreload: true`.
- **`NetworkOnly` (explicitly never cached):** Requests with `Authorization` header, `/api/v1/auth*`, `/api/v1/restaurants*`, `*/conversations*`, `/dashboard*`, `/login*`, and default catch-all.
- **`NetworkFirst` (4s timeout, 24h TTL):** `GET /api/v1/public/restaurants/*` (`palate-public-menus-v1`, max 32 entries) and `GET /m/*` (`palate-public-pages-v1`, max 16 entries).
- **`CacheFirst` (7-day TTL):** `GET /_next/static/*`, `/icons/*`, `/manifest.webmanifest` (`palate-static-assets-v1`, max 96 entries).
- **Secondary `localStorage` Fallback:** `palate:menu-cache:{slug}:{menuId}` (24h TTL) supports offline reloads even on plain-HTTP LAN previews where Service Workers are inactive.

### 2.6 API Client & Workers Staging Toggle
- `frontend/src/lib/api-client.ts` resolves `API_BASE_URL` to `""` (same-origin `/api/*` proxied by Cloudflare Worker) when `NEXT_PUBLIC_PALATE_STAGING === "true"`, else `NEXT_PUBLIC_API_BASE_URL` or `${protocol}//${hostname}:8000`. Automatically injects `Bearer` JWT and performs single-flight mutex token refresh on `401`.
- `frontend/next.config.ts` disables Next.js `cacheComponents` and `partialPrefetching` when `NEXT_PUBLIC_PALATE_STAGING === "true"` to prevent OpenNext Workers HTTP 500 errors on authorized requests.

---

## 3. Backend Architecture (`backend/app/`)

### 3.1 Layered Module Structure
| Layer | Path | Responsibility |
|---|---|---|
| Entrypoint & Middleware | `api/main.py` | FastAPI app factory, CORS, staging proxy token gate, prod path-token block, security headers, request IDs, centralized error handlers, `/health`, `/ready` |
| API Routers (11 modules) | `api/routers/*.py` | 82 versioned endpoints under `/api/v1` (`auth`, `audio`, `restaurants`, `menus`, `ingestion`, `changesets`, `tables`, `qr`, `studio`, `public`, `conversations`) |
| Rate Limiting | `api/rate_limit.py` | Thread-safe bounded `SlidingWindowRateLimiter` (`OrderedDict`, max 10k keys, 60s window) & trusted proxy IP resolver |
| Auth & RBAC | `auth/` | `SupabaseJWKSValidator` (`RS256`/`ES256`, 300s JWKS cache), `DevAuthManager` (local-only ephemeral RS256), `SupabaseAuthClient` (anon-key GoTrue proxy), `require_restaurant_role` |
| Schemas | `schemas/` & `api/schemas.py` | Canonical `RestaurantMenu` snapshot (`Decimal` prices), extraction wire schema, 11 `ManualUpdateOp` union ops, API DTOs |
| Persistence | `db/`, `repositories/`, `services/persistence/` | SQLAlchemy 2.0 ORM (16 models), Psycopg 3 pool (`hide_parameters=True`), `MenuLifecycleService` (immutable revisions, `FOR UPDATE` locks, idempotency, scoped availability publish, rollback) |
| Ingestion Engine | `services/ingestion/` | `UniversalMenuIngestor`, 4 adapters (Image, PDF, Tabular CSV/XLSX, JSON), `MenuIdentityMatcher`, merger, comparator, change applier, manual updates, reviewer |
| AI, RAG & Embeddings | `services/intelligence/`, `providers/` | `GeminiMenuExtractor`, `GeminiIntelligenceProvider`, `GroqIntelligenceProvider`, fastpaths, hard filters, hybrid retrieval, optimizer, deterministic validator, composer, `embedding_sync` |
| AI Menu Studio | `services/studio/engine.py` | Natural-language operation planner, deterministic compiler, dry-run diff preview, proposal apply/reject |
| Speech-to-Text | `services/speech/stt_provider.py` | `GroqWhisperProvider` (`whisper-large-v3-turbo`, zero-retention in-memory) |
| QR Code Service | `services/qr_service.py` | `segno` PNG/SVG generation, WCAG 3.0:1 contrast check, centered logo overlay (`<=18%` width, Error-H), A4 2×2 PDF table cards (PyMuPDF), ZIP bulk export |
| Storage | `storage/` | `ObjectStorage` protocol, `LocalObjectStorage` (HMAC signed URLs + traversal check), `SupabaseObjectStorage` (private bucket) |
| Background Worker | `workers/ingestion_worker.py` | PostgreSQL-backed queue (`FOR UPDATE SKIP LOCKED`, 120s lease, exponential backoff) processing both `ingestion_jobs` and `embedding_sync_jobs` |

---

## 4. Security Boundaries

```mermaid
flowchart LR
  User["Browser / PWA"] -->|"HTTPS Only"| EdgeGW["Cloudflare Worker Gateway"]
  EdgeGW -->|"1. Public UI -> OpenNext"| UI["Next.js Pages"]
  EdgeGW -->|"2. /api/* -> Validate Origin, Strip Cookies, Inject Proxy Token"| FastAPI["FastAPI Backend"]
  FastAPI -->|"3. Verify Proxy Token (hmac.compare_digest)"| MW["Security Middleware"]
  MW -->|"4. Request ID + Rate Limit + JWKS JWT / Session Token"| RBAC["RBAC & Tenant Guard"]
  RBAC -->|"5. SET LOCAL app.current_restaurant_id"| DB["PostgreSQL 17 (RLS Deny-All + Composite Tenant FKs)"]
  RBAC -->|"6. restaurants/{id}/{uuid}_{name}"| Storage["Private Object Storage"]
  FastAPI -->|"7. Zero-Retention Audio / Private No-Cache Turns"| ExternalAI["Gemini / Groq / Whisper"]
```

Key defensive layers:
- **Edge Isolation:** `staging-gateway.mjs` enforces `url.origin === PALATE_STAGING_PUBLIC_ORIGIN`, validates `Origin` on mutating HTTP methods, strips all `Cookie` headers, overwrites any forged `X-Palate-Staging-Proxy-Token`, allowlists forwarded headers, and enforces `Cache-Control: private, no-store` on `/api/*`.
- **Token Hygiene:** Production blocks legacy URL path-token conversation routes (`404`); customer tokens travel strictly via `X-Palate-Session-Token`; Uvicorn access log filter redacts tokens; SQLAlchemy sets `hide_parameters=True`.
- **Upload Safety:** Streaming 64 KiB chunked reads (`read_upload_limited`) abort oversized files before buffering into memory; extension, MIME, magic-byte, and Pillow `Image.verify()` checks block disguised payloads.

---

## 5. Deployment, Runtime Environments & CI/CD

### 5.1 Environment Matrix
| Component | Local Development | Staging (Currently Deployed) | Proposed Production |
|---|---|---|---|
| **Frontend** | `next dev` / `next start` (`127.0.0.1:3000`) | Cloudflare Workers Free (`palate-staging.nayaklabs-ai.workers.dev`) + OpenNext `1.21.0` | Cloudflare Workers (paid plan if traffic exceeds 100k req/day or 10 ms CPU) |
| **Backend API** | `uvicorn` (`127.0.0.1:8000`, `PALATE_ENV=local`, dev auth allowed) | Render Free (`palate-staging-api-sukk.onrender.com`, `512 MB` RAM, sleeps after 15 min idle) | Always-on backend instance (no cold starts) + multi-replica Redis/PG rate limiter |
| **Database** | Docker `postgres:17-alpine` (`127.0.0.1:5433`, `palate_dev`/`palate_test`) | Supabase Free (`sshcnvnhtcmxeyxuwnru`, Mumbai `ap-south-1`, PG `17.12`, pooler) | Supabase Pro / dedicated PG with `prod-ca-2021.crt` (`sslmode=verify-full`) & `NOBYPASSRLS` role |
| **Object Storage** | `LocalObjectStorage` (`.storage/`) | Supabase private bucket `menu-uploads` (`public=False`) | Private bucket + signed CDN URLs for public logos/covers |
| **Ingestion Worker** | Local Python process (`ingestion_worker`) | **Operator-hosted machine** during test windows (Render Free has no worker tier) | Dedicated always-on worker or scheduled Cron/queue trigger |
| **Email / SMTP** | Disabled / dev auth | Supabase default SMTP (capped at 2 emails/hour) | Custom transactional SMTP provider (Resend / SES / Postmark) |

### 5.2 Render Staging Preflight (`scripts/start_staging.py`)
Refuses to boot unless ALL checks pass:
1. Exactly one exact HTTPS origin in `PALATE_CORS_ORIGINS`.
2. `PALATE_ENV == "production"`, `PALATE_ENABLE_DEV_AUTH == False`, `PALATE_STORAGE_BACKEND == "supabase"`, and `len(PALATE_STAGING_PROXY_TOKEN) >= 32`.
3. PostgreSQL `sslmode` in `{"require", "verify-ca", "verify-full"}` (and mandatory `verify-full` whenever `sslrootcert` or `PGSSLROOTCERT` is set).
4. Alembic database revision matches repository script head (no auto-migrate on startup).
5. Starts single-process Uvicorn with `proxy_headers=True` and `forwarded_allow_ips="*"`.

### 5.3 GitHub Actions Pipeline (`.github/workflows/ci.yml`)
1. **`backend-and-frontend`** (`ubuntu-latest` + `postgres:17` service, Python `3.12`, Node `22`): runs `alembic upgrade head`, `pytest -v`, `npm ci`, Playwright Chromium install, `npm run lint`, `npm run build`, boots API + worker (`--loop --poll-interval 0.5`) + Next.js, runs `npx playwright test`.
2. **`cloudflare-build`** (`needs: backend-and-frontend`): sets `NEXT_PUBLIC_PALATE_STAGING=true`, runs `node --test staging-gateway.test.mjs`, `opennextjs-cloudflare build`, `test-workers-preview.sh` (local `wrangler dev` smoke test on `:8799`), and `wrangler deploy --dry-run` enforcing uncompressed bundle `<= 65536 KiB`.
3. **`deploy-cloudflare-staging`** (`needs: cloudflare-build`, `push` to `main` when `PALATE_DEPLOY_CLOUDFLARE == 'true'`): verifies `NEXT_PUBLIC_SUPABASE_URL` & `NEXT_PUBLIC_SUPABASE_ANON_KEY`, builds OpenNext bundle, deploys via `wrangler deploy --keep-vars` in protected environment `cloudflare-staging`.

### 5.4 Environment Variable Catalog (Names & Purposes Only)
- **Core / Security:** `PALATE_ENV`, `PALATE_ENABLE_DEV_AUTH`, `PALATE_STAGING_PROXY_TOKEN`, `PALATE_CORS_ORIGINS`, `PALATE_TRUST_PROXY_HEADERS`, `PORT`, `PYTHON_VERSION`.
- **AI Providers:** `GEMINI_API_KEY`, `GEMINI_MODEL` (`gemini-2.5-flash`), `GROQ_API_KEY`, `GROQ_MODEL_NAME` (`openai/gpt-oss-20b`), `PALATE_AI_ARCHITECTURE` (`adaptive_hybrid`).
- **Database:** `DATABASE_URL`, `TEST_DATABASE_URL`, `HOSTED_DATABASE_URL`, `DATABASE_ECHO`, `DATABASE_POOL_SIZE` (default `5`; Render `2`), `DATABASE_MAX_OVERFLOW` (default `10`; Render `1`), `PGSSLROOTCERT`, `ALLOW_HOSTED_TEST_DB`, `RUN_CLOUD_TESTS`.
- **Supabase:** `SUPABASE_PROJECT_REF`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_STORAGE_BUCKET`.
- **Storage, Limits & Ingestion:** `PALATE_STORAGE_BACKEND`, `PALATE_LOCAL_STORAGE_DIR`, `PALATE_CACHE_DIR`, `PALATE_RATE_LIMIT_INGEST_PER_MIN`, `PALATE_RATE_LIMIT_CHAT_PER_MIN`, `PALATE_RATE_LIMIT_AUTH_PER_MIN`, `PALATE_RATE_LIMIT_STUDIO_PER_MIN`, `PALATE_RATE_LIMIT_QR_PER_MIN`, `PALATE_MAX_UPLOAD_FILES`, `PALATE_MAX_IMAGE_SIZE_MB`, `PALATE_MAX_FILE_SIZE_MB`, `PALATE_MAX_PDF_PAGES`, `PALATE_MAX_SPREADSHEET_ROWS`, `PALATE_PDF_MIN_TEXT_CHARS`, `PALATE_MAX_RETRIES`.
- **Frontend / Workers / CI:** `NEXT_PUBLIC_PALATE_STAGING`, `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `PALATE_LAN_IP`, `PLAYWRIGHT_BASE_URL`, `PALATE_STAGING_API_ORIGIN`, `PALATE_STAGING_PUBLIC_ORIGIN`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `PALATE_DEPLOY_CLOUDFLARE`, `WRANGLER_SEND_METRICS`.

---

## 6. Related Documentation
- [Master PRD](../PRD.md)
- [Database Architecture](DATABASE_ARCHITECTURE.md)
- [AI, Embedding & RAG Architecture](AI_AND_RAG_ARCHITECTURE.md)
- [User Flows](USER_FLOWS.md)
