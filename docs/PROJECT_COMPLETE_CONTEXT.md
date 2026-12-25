# Palate — Complete Project Context, Architecture, RAG & Embeddings Guide

> **Authoritative Single-File Reference**
> - **Product:** Palate by NayakLabs — AI-powered conversational restaurant menu platform & mobile-first PWA
> - **Repository:** `https://github.com/er-surajnayak/palate`
> - **Branch & Baseline:** `main` (`c607189`) + local audio input recovery & STT fixes (uncommitted in working tree; see Section 9.2)
> - **Note on Branch Divergence:** Some historical architecture docs reference local branch `feature/palate-dashboard-visual-redesign` (`d092810`, migration `0007_step2_stabilization_security.py`, `/reset-password`). On **this checkout (`main` at `c607189`)**, Alembic migrations `0001`–`0006` are present, standard IBM Carbon themes are used in the dashboard, and commit `67717d5` configures Gemini primary for Ask Palate chat while keeping Groq for Studio & Whisper. Both baselines are clearly distinguished below.

---

## Table of Contents

1. [Product Overview & Vision](#1-product-overview--vision)
2. [Complete Repository & Module Map](#2-complete-repository--module-map)
3. [System Architecture](#3-system-architecture)
4. [Universal Multimodal Ingestion & Intelligent Update Engine](#4-universal-multimodal-ingestion--intelligent-update-engine)
5. [Database & Persistence Architecture](#5-database--persistence-architecture)
6. [AI Provider Matrix & Model Routing](#6-ai-provider-matrix--model-routing)
7. [Embeddings Architecture (Deep Dive)](#7-embeddings-architecture-deep-dive)
8. [Production RAG Pipeline — Ask Palate (Deep Dive)](#8-production-rag-pipeline--ask-palate-deep-dive)
9. [AI Menu Studio & Voice Dictation Pipeline](#9-ai-menu-studio--voice-dictation-pipeline)
10. [Operations: Environment Variables, Local Dev, Testing & Deployment](#10-operations-environment-variables-local-dev-testing--deployment)

---

## 1. Product Overview & Vision

### 1.1 What Is Palate?
**Palate** (by NayakLabs) is an AI-powered conversational restaurant menu management and mobile-first digital dining SaaS platform. Restaurants struggle with static PDF menus, error-prone manual updates, fragmented modifier/allergen tracking, and diners who want instant answers to dietary, budget, and group-meal questions without waiting for staff.

Palate solves these problems through **two tightly coupled, CSS- and auth-isolated experiences** powered by a single FastAPI v1 backend and PostgreSQL 17 authoritative JSONB snapshot engine:

1. **Restaurant Management Dashboard (`/dashboard/*`):** Multi-tenant workspace for owners, managers, and staff featuring:
   - Universal multimodal menu ingestion (images via Gemini Vision, digital/scanned/mixed PDFs, CSV, Excel `.xlsx`, JSON, and typed manual operations).
   - Intelligent change-set diffing, duplicate/ambiguity detection, and conflict resolution.
   - Immutable revision history with independent Draft vs. Published pointers, scoped live availability toggling (86-ing dishes without leaking draft edits), and one-click non-destructive rollback.
   - Permanent table-specific QR code generation, WCAG contrast checks, logo overlays, and printable A4 PDF table cards + ZIP bulk export.
   - Privacy-conscious QR engagement analytics (daily trend & table attribution).
   - **AI Menu Studio:** Conversational menu creation/editing with Groq Whisper voice dictation, microphone device selection, and dry-run before/after diff previews.
2. **Customer-Facing Digital Dining PWA (`/m/[slug]`):** Zero-install, offline-capable mobile web app accessed via QR code (`?menu=`, `?t=`, `?table=`):
   - Fast search, category/dietary/budget/availability filtering, detailed dish sheets (variants, add-ons, combos, allergens).
   - Deterministic minor-unit pricing and meal shortlist builder.
   - Dark mode and offline fallback via Serwist (`/sw.js`) + `localStorage`.
   - **Ask Palate:** Safety-validated conversational dining assistant powered by the `adaptive_hybrid` RAG pipeline with deterministic hard-constraint filtering and zero hallucinated dishes, prices, or allergen guarantees.

### 1.2 User Personas & RBAC Hierarchy
Palate enforces a strict 3-tier restaurant-scoped RBAC hierarchy (`ROLE_LEVEL` in `backend/app/auth/dependencies.py`):

**`staff` (1) < `manager` (2) < `owner` (3)**

*(There is no separate internal platform/super-admin role or `/admin` route; `/dashboard` is the operator portal.)*

| Persona | Role / Level | Key Capabilities | Primary Screens |
|---|---|---|---|
| **Restaurant Owner** | `owner` (3) | All `manager` permissions + restaurant settings (`PATCH /restaurants/{id}`), team role governance | `/dashboard`, `/dashboard/restaurants`, `/dashboard/profile`, `/dashboard/settings` |
| **Restaurant Manager** | `manager` (2) | All `staff` permissions + menu creation, asset uploads, all 11 manual menu ops, review/publish/rollback, manual embedding sync, ingestion upload/resume/cancel, change-set review/apply, table CRUD/bulk, AI Menu Studio | `/dashboard/studio`, `/dashboard/import`, `/dashboard/menu`, `/dashboard/review`, `/dashboard/revisions`, `/dashboard/tables`, `/dashboard/qr`, `/dashboard/analytics` |
| **Restaurant Staff** | `staff` (1) | Read-only access to menus/revisions/audit/jobs/tables/QRs/analytics; write restricted to `ChangeAvailabilityOp` & scoped live availability publish | `/dashboard`, `/dashboard/menu`, `/dashboard/revisions`, `/dashboard/tables`, `/dashboard/qr`, `/dashboard/analytics` |
| **Restaurant Customer** | Anonymous | Public published-only menu/assets/table resolution, deduplicated `qr_landing`/`menu_view` analytics events, session-token-scoped Ask Palate chat (24h TTL) | `/m/[slug]` |

### 1.3 Key Engineering Principles (`AGENTS.md`)
- **CLI-First & API-First:** Prefer official CLIs (`psql`, `alembic`, `supabase`, `gh`, `uv`) and programmatic APIs.
- **Idempotent Setup:** Setup, DB provisioning, and migrations are safe to re-run without destroying data.
- **Zero Credential Exposure:** Never print, log, or commit API keys, DB passwords, connection strings, or private datasets.
- **No Unapproved Paid Infrastructure:** Target free-tier staging (Cloudflare Workers Free, Render Free, Supabase Free, Gemini/Groq free tiers).
- **Schema Synchronization:** Backend OpenAPI changes require regenerating `frontend/openapi.json` and `frontend/src/lib/api-types.ts`.

### 1.4 Non-Functional Targets & Measured Evidence
| Metric | Target | Verified Evidence |
|---|---|---|
| Token efficiency vs. full-context prompting | `>= 90%` reduction | `93.7%` reduction in Phase 4A.1 benchmark |
| Allergen & budget safety violations | `0` final violations | `0` across Phase 4A.1, Phase 5C, and pytest suites |
| Menu publish latency (excluding async embedding sync) | `< 500 ms` | `15.19 ms` measured locally |
| Conversational Ask Palate latency | `< 3s` median / `< 6s` P95 | Live uncached Gemini calls can exceed target; fastpath turns avoid LLM overhead |

---

## 2. Complete Repository & Module Map

```text
palate/
├── .env.example                       # Non-secret environment variable template
├── AGENTS.md                          # Permanent engineering, security & AWS rules
├── Makefile                           # CLI-first setup, migrate, dev, test & cloud targets
├── pyproject.toml / requirements.txt  # Python 3.12+ backend dependencies
├── render.yaml                        # Render Free staging web service manifest
├── alembic.ini                        # Alembic configuration
├── alembic/versions/                  # Sequential PostgreSQL migrations (0001–0006 on main)
│   ├── 0001_phase2a_initial_schema.py
│   ├── 0002_phase2b_auth_and_jobs.py
│   ├── 0003_phase4b_conversations_and_embeddings.py
│   ├── 0004_phase5a_request_replay.py
│   ├── 0005_r1_r2_workspace_tables_qr_analytics.py
│   └── 0006_r3_studio_and_embeddings.py
├── backend/app/
│   ├── api/
│   │   ├── main.py                    # FastAPI app factory, middleware, error handlers, /health, /ready
│   │   ├── rate_limit.py              # SlidingWindowRateLimiter (OrderedDict, max 10k keys, 60s window)
│   │   ├── schemas.py                 # API request/response DTOs
│   │   └── routers/                   # 11 versioned routers mounted under /api/v1
│   │       ├── audio.py               # POST /api/v1/audio/transcribe (zero-retention STT)
│   │       ├── auth.py                # Auth, dev-login, Google OAuth URL, profile
│   │       ├── changesets.py          # Diff preview, conflict resolution, atomic apply
│   │       ├── conversations.py       # Ask Palate session/message/SSE endpoints
│   │       ├── ingestion.py           # Multi-format upload, jobs, resume, cancel
│   │       ├── menus.py               # Menu CRUD, revisions, publish, rollback, availability, embedding-status/sync
│   │       ├── public.py              # Unauthenticated published menu, assets, table resolution, QR events
│   │       ├── qr.py                  # QR PNG/SVG/ZIP/PDF generation & contrast check
│   │       ├── restaurants.py         # Restaurant CRUD, branding, logo/cover, memberships, analytics
│   │       ├── studio.py              # AI Menu Studio sessions, chat, proposal apply/reject, file ingest
│   │       └── tables.py              # Individual/bulk table CRUD, archive/restore
│   ├── auth/                          # dependencies.py, dev_auth.py, jwt_verifier.py, supabase_auth_client.py
│   ├── core/config.py                 # Pydantic Settings (env loading & defaults)
│   ├── db/                            # models.py (16 ORM models), session.py (pool & transaction scope)
│   ├── providers/gemini_client.py     # GeminiMenuExtractor (Vision extraction + cache + retries)
│   ├── repositories/menu_repository.py# Tenant-scoped DB repository queries & index rebuild
│   ├── schemas/                       # menu.py (canonical RestaurantMenu v1.4), extraction.py, updates.py
│   ├── services/
│   │   ├── qr_service.py              # segno QR, WCAG contrast, logo overlay, PyMuPDF A4 cards, ZIP
│   │   ├── ingestion/                 # pipeline, universal_ingestor, identity, merger, comparator,
│   │   │   │                          # change_applier, manual_updates, reviewer, cache, image_validator, cli
│   │   │   └── adapters/              # base, image_adapter, pdf_adapter, tabular_adapter, json_adapter
│   │   ├── intelligence/              # RAG, Embeddings & Safety Engine
│   │   │   ├── provider.py            # GeminiIntelligenceProvider & GroqIntelligenceProvider
│   │   │   ├── retrieval.py           # Semantic fingerprints, embeddings sync, hard filters, hybrid scoring
│   │   │   ├── embedding_sync.py      # Durable embedding_sync_jobs lifecycle, lease, retry, coverage
│   │   │   ├── fastpath.py            # 7 deterministic fastpath routers
│   │   │   ├── optimizer.py           # Bounded group meal-combination optimizer
│   │   │   ├── validator.py           # Injection guard, minor-unit pricing, allergen/budget safety audit
│   │   │   ├── composer.py            # Grounded response text & recommendation cards
│   │   │   ├── context.py             # Context window formatting
│   │   │   ├── schemas.py             # DiningPreferences, ExtractedTurnIntent, LLMRecommendationDraft, etc.
│   │   │   └── service.py             # ConversationalIntelligenceService (10-stage orchestrator)
│   │   ├── persistence/lifecycle_service.py # Immutable revisions, concurrency, publish, rollback
│   │   ├── speech/stt_provider.py     # GroqWhisperProvider (whisper-large-v3-turbo)
│   │   └── studio/engine.py           # AI Menu Studio planner, compiler & dry-run preview
│   ├── storage/                       # base.py, local.py (HMAC signed URLs), supabase_storage.py
│   └── workers/ingestion_worker.py    # Async PG queue worker (ingestion_jobs + embedding_sync_jobs)
├── frontend/src/
│   ├── app/
│   │   ├── layout.tsx                 # Root layout (Space Grotesk font + QueryProvider only)
│   │   ├── manifest.ts / sw.ts        # PWA manifest & Serwist offline service worker
│   │   ├── login/                     # Auth portal (Dev Login on local; Supabase Auth live)
│   │   ├── dashboard/                 # Operator portal (Carbon + AppShell)
│   │   │   ├── page.tsx               # Overview KPIs & activity
│   │   │   ├── restaurants/           # Portfolio & workspace creation
│   │   │   ├── profile/               # Branding, assets, hours, tags
│   │   │   ├── studio/page.tsx        # AI Menu Studio + voice dictation + mic selector
│   │   │   ├── import/                # Multi-format menu ingestion
│   │   │   ├── menu/                  # Universal Menu Editor & live availability
│   │   │   ├── review/                # Change-set diff review & conflict resolution
│   │   │   ├── revisions/             # Draft vs. Live timeline, publish & rollback
│   │   │   ├── tables/                # Table CRUD & immutable public_code
│   │   │   ├── qr/                    # QR customization & export
│   │   │   ├── analytics/             # QR engagement & table attribution
│   │   │   └── settings/              # Owner settings & team memberships
│   │   └── m/[slug]/page.tsx          # Public Customer Menu PWA (Tailwind + Framer Motion, no Carbon)
│   ├── components/
│   │   ├── AppShell.tsx               # Dashboard navigation shell
│   │   ├── PortalProviders.tsx        # Scoped Carbon CSS, Theme, Toast, Auth providers
│   │   ├── QueryProvider.tsx          # TanStack Query client provider
│   │   ├── VoiceDictationButton.tsx   # Mic enumeration, HFP warmup, AnalyserNode, RMS gate, recorder
│   │   └── customer/                  # AskPalateView, AskPalateCards, DishDetailSheet, ShortlistSheet
│   ├── context/                       # AuthContext, ThemeContext, ToastContext
│   ├── lib/                           # api-client.ts, api-types.ts, supabase.ts, customer/*
│   └── styles/                        # customer.css, globals.scss
├── scripts/                           # DB setup, RLS configuration, mobile preview seed, start_staging.py
├── tests/                             # 23 pytest modules incl. test_audio_stt.py & test_r3_studio_and_voice.py
├── frontend/tests/                    # 8 Playwright E2E specs incl. audio-dictation.spec.ts
├── experiments/                       # Offline Phase 2A DB & Phase 4A RAG comparison harness
└── docs/                              # PRD, architecture specs, phase reports, testing audits
```

---

## 3. System Architecture

### 3.1 High-Level Platform Diagram

```mermaid
flowchart TD
  subgraph Clients["Client Surfaces"]
    Owner["Restaurant Operator (Owner / Manager / Staff)"]
    Guest["Diner Mobile Browser / Installed PWA"]
  end

  subgraph Edge["Frontend & Edge — Cloudflare Workers + OpenNext 1.21.0"]
    GW["staging-gateway.mjs (Origin Check, Cookie Strip, Proxy Token Inject)"]
    Dash["Dashboard Portal (/dashboard/*, /login)"]
    PWA["Customer Menu PWA (/m/[slug], Serwist /sw.js)"]
  end

  subgraph Backend["API & Worker Tier"]
    API["FastAPI v1 Server (Render Free — scripts/start_staging.py)"]
    Worker["Ingestion & Embedding Worker (CLI Loop)"]
  end

  subgraph Data["Supabase Managed Data Plane (Mumbai ap-south-1)"]
    PG["PostgreSQL 17 (16 Tables, RLS Deny-All, JSONB Snapshots)"]
    Auth["Supabase Auth (GoTrue, JWKS RS256/ES256, Google OAuth)"]
    Store["Supabase Storage (Private Bucket: menu-uploads)"]
  end

  subgraph AI["External AI Providers"]
    Gemini["Google Gemini 2.5 Flash (Vision & Customer Chat)"]
    GeminiEmb["Gemini Embeddings (gemini-embedding-001, 3072-dim)"]
    Groq["Groq LLM (openai/gpt-oss-20b — Studio Planning)"]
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

### 3.2 Technology Stack Summary

| Layer | Technology / Library | Version / Detail |
|---|---|---|
| Frontend Framework | Next.js (App Router, `--webpack` for Serwist) | `16.5.1` |
| UI Runtime | React / React DOM | `19.3.1` |
| Language & Validation | TypeScript (strict) / Zod / React Hook Form | `^5` / `^4.6.7` / `^7.93.0` |
| Server State | TanStack React Query | `^5.108.7` (`staleTime: 15s`, `retry: 1`) |
| Dashboard UI | IBM Carbon (`@carbon/react`, `@carbon/icons-react`, `sass`) | `^1.122.1` |
| Customer PWA UI | Tailwind CSS v4 + Framer Motion + Lucide React | `^4.3.5` / `^15.0.2` / `^1.89.0` |
| Offline PWA | `@serwist/next` / `serwist` | `^9.6.0` |
| Edge Hosting | `@opennextjs/cloudflare` / `wrangler` | `1.21.0` / `4.173.1` |
| Backend API | FastAPI + Uvicorn + Pydantic v2 | Python `3.12+` |
| Database / ORM | PostgreSQL 17 + SQLAlchemy 2.0 + Psycopg 3 + Alembic | Pooled (`hide_parameters=True`) |
| Auth | Supabase Auth (GoTrue, JWKS `RS256`/`ES256`) + local-only Dev Auth (`RS256`) | `pyjwt[crypto]` |
| Document/Image Processing | PyMuPDF (`pymupdf`), OpenPyXL, Pillow, RapidFuzz, Segno | Deterministic + Vision hybrid |
| AI / Speech | `google-genai`, `httpx` (Groq LLM & Groq Whisper) | Zero audio retention |
| Testing | `pytest` + Playwright (`@playwright/test`) | `^1.65.2` |

### 3.3 Provider & CSS Isolation
- `frontend/src/app/layout.tsx` loads `Space_Grotesk` and mounts **only** `<QueryProvider>`. Neither Carbon CSS nor `AuthProvider` is loaded globally.
- **Dashboard Portal (`/login`, `/dashboard/*`)** wraps children in `PortalProviders.tsx` (`@carbon/styles/css/styles.css`, `globals.scss`, `PalateThemeProvider`, `ToastProvider`, `AuthProvider`).
- **Customer Menu PWA (`/m/[slug]`)** uses only Tailwind CSS v4, `customer.css`, Framer Motion, and Lucide — **zero Carbon CSS and zero `AuthProvider`** — keeping mobile bundle size small and preventing style leakage.

### 3.4 Serwist Offline PWA Caching (`frontend/src/app/sw.ts`)
- Active in production builds (`disable: process.env.NODE_ENV === 'development'`), `skipWaiting: true`, `clientsClaim: true`, `navigationPreload: true`.
- **`NetworkOnly` (never cached):** Requests with `Authorization` header, `/api/v1/auth*`, `/api/v1/restaurants*`, `*/conversations*`, `/dashboard*`, `/login*`, and default catch-all.
- **`NetworkFirst` (4s timeout, 24h TTL):** `GET /api/v1/public/restaurants/*` (`palate-public-menus-v1`, max 32 entries) and `GET /m/*` (`palate-public-pages-v1`, max 16 entries).
- **`CacheFirst` (7-day TTL):** `GET /_next/static/*`, `/icons/*`, `/manifest.webmanifest` (`palate-static-assets-v1`, max 96 entries).
- **Secondary Fallback:** `localStorage` (`palate:menu-cache:{slug}:{menuId}`, 24h TTL) supports offline reloads on plain-HTTP LAN previews where Service Workers do not register.

### 3.5 Security Boundaries
- **Edge Gateway (`staging-gateway.mjs`):** Validates `Origin` on mutating requests, strips cookies, injects/overwrites `X-Palate-Staging-Proxy-Token` (`hmac.compare_digest` in FastAPI), and enforces `Cache-Control: private, no-store` on `/api/*`.
- **Auth & Session Hygiene:** JWKS-verified Bearer JWT (`RS256`/`ES256`, 300s cache) for operators; customer tokens travel via `X-Palate-Session-Token` (production blocks URL path-token routes with `404`).
- **Rate Limiting:** Thread-safe bounded `SlidingWindowRateLimiter` (`OrderedDict`, max 10k keys, 60s window) protecting auth, ingest, studio, QR, chat, and STT endpoints.
- **Upload Safety:** Bounded reads (streaming/capped before full buffering), extension/MIME allowlists, magic-byte & Pillow validation, tenant-isolated keys (`restaurants/{restaurant_id}/{uuid}_{filename}`), and HMAC-signed local URLs.
- **API Client Resilience (`api-client.ts`):** `API_BASE_URL` resolves to `""` (same-origin proxy) when `NEXT_PUBLIC_PALATE_STAGING === "true"`, injects `Bearer` JWT, performs single-flight mutex token refresh on `401`, and safely guards `JSON.parse` so non-JSON proxy errors produce `ApiError`.

---

## 4. Universal Multimodal Ingestion & Intelligent Update Engine

Palate accepts raw menus in virtually any format and produces a strictly typed, reviewable canonical `RestaurantMenu` (`schema_version="1.4"`, `Decimal` prices).

### 4.1 Format Adapters (`backend/app/services/ingestion/adapters/`)
| Adapter | Formats | Extraction Strategy | Gemini Required? |
|---|---|---|---|
| `ImageMenuAdapter` | `.jpg`, `.jpeg`, `.png`, `.webp` | Validates via Pillow + `GeminiMenuExtractor` (`gemini-2.5-flash`, prompt `v3`, temp `0.1`, disk cache SHA-256) | Yes |
| `PdfMenuAdapter` | `.pdf` (text, scanned, mixed) | Adaptive per-page routing via PyMuPDF: pages with `>= 40` text chars use deterministic parsing; scanned pages render at 150 DPI for Gemini Vision | Only for scanned pages |
| `TabularMenuAdapter` | `.csv`, `.xlsx` | `utf-8-sig`/`latin-1` CSV & OpenPyXL XLSX parsing with column-mapping detection; returns `needs_review` if ambiguous (`POST .../resume`) | No |
| `JsonMenuAdapter` | `.json` | Structured JSON import; forces `EXTRACTION_GENERATED` origin | No |

### 4.2 Intelligent Update Modes & Diff Pipeline
- **3 Ingestion Modes:** `create_new` (fresh menu snapshot), `merge_update` (non-destructive update preserving persistent IDs & unchanged fields), `full_replacement` (diffed full menu replacement).
- **Persistent Identity (`identity.py`):** `MenuIdentityMatcher` keeps stable `item_id` values across menu edits and re-imports so embeddings, revision diffs, and historical references remain consistent.
- **Duplicate & Ambiguity Guard (`merger.py`):** Uses `0.88` fuzzy similarity + 43 qualifier tokens and **never auto-merges** ambiguous matches — flags them in `menu_change_sets` for operator resolution (`select_existing` / `create_distinct` / `reject`).
- **Atomic & Idempotent Application (`change_applier.py`, `lifecycle_service.py`):** Locks `menus` + `menu_change_sets` with `SELECT ... FOR UPDATE`, verifies both `base_revision_number` and `base_content_hash` (`409 Conflict` on drift), writes a new immutable `menu_revisions` row, rebuilds `menu_item_index`, and logs `AuditLog`.
- **Background Worker (`backend/app/workers/ingestion_worker.py`):** Polls PostgreSQL via `FOR UPDATE SKIP LOCKED` with a 120s lease and exponential backoff, processing both `ingestion_jobs` and `embedding_sync_jobs`.

---

## 5. Database & Persistence Architecture

### 5.1 Engine & Session (`backend/app/db/session.py`)
- SQLAlchemy 2.0 `DeclarativeBase` + Psycopg 3 (`postgresql+psycopg://`).
- Pool defaults: `pool_size=5` (`2` on Render Free), `max_overflow=10` (`1` on Render Free), `pool_pre_ping=True`, `hide_parameters=True`, `autoflush=False`, `expire_on_commit=False`.

### 5.2 Complete Entity-Relationship Diagram (All 16 Tables)

```mermaid
erDiagram
  restaurants ||--o{ menus : "owns"
  restaurants ||--o{ restaurant_memberships : "grants access"
  user_profiles ||--o{ restaurant_memberships : "holds"
  restaurants ||--o{ restaurant_tables : "configures"
  restaurants ||--o{ qr_visit_events : "records"
  restaurant_tables ||--o{ qr_visit_events : "attributes"
  menus ||--o{ qr_visit_events : "tracks"
  menus ||--o{ menu_revisions : "versions"
  menu_revisions ||--o{ menu_revisions : "parent_revision_id"
  menu_revisions ||--o{ menu_item_index : "projects"
  menus ||--o{ ingestion_jobs : "ingests"
  menu_revisions ||--o{ ingestion_jobs : "resulting_revision"
  menu_change_sets ||--o{ ingestion_jobs : "resulting_change_set"
  menus ||--o{ menu_change_sets : "diffs"
  menu_revisions ||--o{ menu_change_sets : "applied_revision"
  restaurants ||--o{ audit_logs : "audits"
  menus ||--o{ audit_logs : "tracks"
  menu_revisions ||--o{ audit_logs : "logs"
  menus ||--o{ conversation_sessions : "grounds"
  restaurant_tables ||--o{ conversation_sessions : "table_id"
  conversation_sessions ||--o{ conversation_requests : "replays"
  menus ||--o{ menu_item_embeddings : "embeds"
  menus ||--o{ embedding_sync_jobs : "syncs"
  menu_revisions ||--o{ embedding_sync_jobs : "targets"
  restaurants ||--o{ menu_studio_sessions : "scopes"
  menus ||--o{ menu_studio_sessions : "targets"
  user_profiles ||--o{ menu_studio_sessions : "owns"

  restaurants { uuid id PK; string slug UK; string currency; string timezone; jsonb branding_metadata; string logo_storage_key; string cover_storage_key }
  user_profiles { uuid id PK; string email UK; bool is_active }
  restaurant_memberships { uuid id PK; uuid restaurant_id FK; uuid user_id FK; string role }
  menus { uuid id PK; uuid restaurant_id FK; string name; uuid current_draft_revision_id FK; uuid current_published_revision_id FK }
  menu_revisions { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; int revision_number; uuid parent_revision_id FK; jsonb snapshot; string content_hash; string review_status }
  menu_item_index { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; uuid revision_id FK; string persistent_item_id; numeric base_price; string dietary_type; string availability }
  ingestion_jobs { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; string mode; string status; string idempotency_key; int attempt_count }
  menu_change_sets { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; int base_revision_number; string base_content_hash; jsonb payload; bool applied }
  audit_logs { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; uuid revision_id FK; string action; string actor }
  restaurant_tables { uuid id PK; uuid restaurant_id FK; string public_code UK; string name; string section; bool is_archived }
  qr_visit_events { uuid id PK; uuid restaurant_id FK; uuid table_id FK; uuid menu_id FK; string event_type; string anonymous_session_id }
  conversation_sessions { uuid id PK; string session_token UK; uuid restaurant_id FK; uuid menu_id FK; uuid table_id FK; jsonb messages; jsonb preferences; timestamptz expires_at }
  conversation_requests { uuid id PK; uuid session_id FK; string request_id; string payload_hash; uuid revision_id; jsonb response }
  menu_item_embeddings { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; string item_id; string content_fingerprint; string embedding_model; jsonb vector }
  embedding_sync_jobs { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; uuid revision_id FK; string embedding_model; string status; int attempt_count }
  menu_studio_sessions { uuid id PK; uuid restaurant_id FK; uuid menu_id FK; uuid user_id FK; jsonb messages; jsonb pending_proposal; string status }
```

### 5.3 Alembic Migration History (On `main`)
| Revision | File | Summary |
|---|---|---|
| `0001_phase2a_initial` | `0001_phase2a_initial_schema.py` | 7 core tables (`restaurants`, `menus`, `menu_revisions`, `menu_item_index`, `ingestion_jobs`, `menu_change_sets`, `audit_logs`) + circular draft/published FKs |
| `0002_phase2b_auth_and_jobs` | `0002_phase2b_auth_and_jobs.py` | `branding_metadata`, async worker lease/idempotency columns on `ingestion_jobs`, `user_profiles`, `restaurant_memberships` |
| `0003_phase4b_ai` | `0003_phase4b_conversations_and_embeddings.py` | `conversation_sessions`, `menu_item_embeddings` |
| `0004_phase5a_requests` | `0004_phase5a_request_replay.py` | `conversation_requests` (+ RLS) |
| `0005_r1_r2_workspace` | `0005_r1_r2_workspace_tables_qr_analytics.py` | Restaurant profile/asset columns, `restaurant_tables`, `qr_visit_events`, `conversation_sessions.table_id` (+ RLS) |
| `0006_r3_studio_emb` | `0006_r3_studio_and_embeddings.py` | `embedding_sync_jobs`, `menu_studio_sessions` (+ RLS) |

*(Note: A stabilization branch separately defines `0007_step2_stabilization_security.py` to backfill RLS on `0001`–`0003`, add composite tenant FKs, menu-scoped ingestion idempotency, and a role `CHECK` constraint; it is not yet merged into `main`.)*

### 5.4 Authoritative Snapshot & Row-Level Security (RLS) Model
- **Single Source of Truth:** `menu_revisions.snapshot` (JSONB, validated via Pydantic `RestaurantMenu`, `schema_version="1.4"`). `menu_item_index` is a derived projection rebuilt atomically per revision.
- **Immutable History:** Rows in `menu_revisions` are never mutated in place. Every edit, import, availability publish, or rollback inserts `revision_number = latest + 1` with `parent_revision_id` and SHA-256 `content_hash`.
- **Draft vs. Published Isolation:** `menus.current_draft_revision_id` and `menus.current_published_revision_id` evolve independently. Customers and Ask Palate **only** read `current_published_revision_id`.
- **Scoped Live Availability Publish:** Applies `ChangeAvailabilityOp` directly to the published snapshot without publishing pending draft edits; syncs diverged drafts as a second immutable revision if present.
- **Non-Destructive Rollback:** Clones the target revision into a new revision (requiring `review_status == "reviewed"` if publishing), preserves full history, and triggers embedding sync if published.
- **RLS Deny-All:** All public Supabase tables enable PostgreSQL Row-Level Security with **zero permissive policies**, blocking direct PostgREST `anon`/`authenticated` access. FastAPI enforces tenant isolation via verified membership checks and transaction-local `set_config('app.current_restaurant_id', ...)`.

---

## 6. AI Provider Matrix & Model Routing

### 6.1 Provider Classes & Defaults
| Class | File | Default Model | Timeout | Retries | Disk Cache |
|---|---|---|---|---|---|
| `GeminiMenuExtractor` | `backend/app/providers/gemini_client.py` | `gemini-2.5-flash` (`GEMINI_MODEL`, prompt `v3`, temp `0.1`) | SDK default | Up to `PALATE_MAX_RETRIES` (`3`), backoff `2s, 4s` on `429/5xx` | SHA-256(`v2:model:prompt:image`) |
| `GeminiIntelligenceProvider` | `backend/app/services/intelligence/provider.py` | `gemini-2.5-flash` / `gemini-embedding-001` (temp `0.1`) | `4.5s` (`HttpOptions(timeout=4500)`) | Clamped `1..2`, `0.2s` on `500/503` | Private turns (`4b_intent`, `4b_waiter_*`) **never cached** |
| `GroqIntelligenceProvider` | `backend/app/services/intelligence/provider.py` | `openai/gpt-oss-20b` (`GROQ_MODEL_NAME`, JSON mode, temp `0.1`) | `12.0s` (`httpx`) | Clamped `1..2`, `0.35s * attempt` on `429/502/503/504` | Never disk-cached |
| `GroqWhisperProvider` | `backend/app/services/speech/stt_provider.py` | `whisper-large-v3-turbo` (temp `0`) | `20.0s` (`httpx`) | `0` | Zero retention (in-memory only) |

### 6.2 Task-to-Provider Routing on `main` (`67717d5`)
| Task | Primary Provider | Fallback When Unavailable |
|---|---|---|
| **Customer Ask Palate Chat** | **Gemini** (`gemini-2.5-flash`) if `GEMINI_API_KEY` set, else Groq | Deterministic fastpaths still succeed; LLM turns degrade or return `503` |
| **AI Menu Studio Planning** | **Groq** (`openai/gpt-oss-20b`) if `GROQ_API_KEY` set, else Gemini | HTTP `503` |
| **Dish & Query Embeddings** | **Gemini** (`gemini-embedding-001`) | Lexical retrieval fallback (`lexical_index_pending` / `lexical_fallback_on_emb_error`) |
| **Multimodal Menu Extraction** | **Gemini** (`gemini-2.5-flash`) | CSV/XLSX/digital PDF/JSON run deterministically without Gemini |
| **Voice Dictation STT** | **Groq Whisper** (`whisper-large-v3-turbo`) | HTTP `503` |

> **Known Provider-Sharing Caveat (`studio.py`):** `_get_studio_provider` checks `app.state.intelligence_provider` before constructing Groq. If a customer Ask Palate request warms `app.state.intelligence_provider` with Gemini first, Studio may reuse that cached Gemini instance instead of Groq.

---

## 7. Embeddings Architecture (Deep Dive)

### 7.1 Why Dish-Level Structured Embeddings (Not PDF Chunking)?
Restaurant menus are **structured domain records** (categories, subcategories, items, variants, add-ons, combos, dietary types, allergens, prices). Naive fixed-size chunking of PDF text destroys parent/child relationships between dishes and modifiers, blurs dietary flags across adjacent rows, and mixes prices across items. Palate therefore generates **exactly one semantic vector per active, non-archived menu item**, stored in PostgreSQL (`menu_item_embeddings`).

### 7.2 Model, Storage & Exact Semantic Fingerprint
- **Embedding Model:** `gemini-embedding-001` (hardcoded default in `provider.py` and `embedding_sync.py`; no `output_dimensionality` override).
- **Dimensions & Storage:** Native **3072-dim** float arrays stored in PostgreSQL JSONB (`menu_item_embeddings.vector`), keyed uniquely by `(menu_id, item_id, embedding_model)`.
- **Batch Size:** `50` texts per Gemini embedding API call.
- **Exact Fingerprint Algorithm (`backend/app/services/intelligence/retrieval.py:compute_semantic_fingerprint`):**

```python
semantic_text = " | ".join(
    p for p in [
        item.normalised_name or item.original_name,
        cat_name,
        sub_name or "",
        item.dietary_type.value,
        item.description or "",
        ", ".join(item.ingredients),
    ]
    if p
)
content_fingerprint = hashlib.sha256(semantic_text.encode("utf-8")).hexdigest()
```

### 7.3 Excluded Fields → Zero-Cost Price & Availability Updates
These fields are **intentionally excluded** from `semantic_text` and `content_fingerprint`:
- `base_price` and `price_variants`
- `availability`
- `allergen_info` *(enforced deterministically via hard filtering, never by vector similarity)*
- `addon_groups`, `combo_components`, `is_combo`
- `portion_size`, `preparation_variants`, `source`, `extraction_confidence`

**Result:** Updating a dish's price or marking it unavailable (86-ing) produces the exact same SHA-256 fingerprint, triggers **zero external embedding API calls**, and immediately reuses the existing cached vector in `menu_item_embeddings`. Archived items (`is_archived=True`) are excluded from `iter_active_items()` and pruned from `menu_item_embeddings` as `obsolete_item_ids`.

### 7.4 Durable Synchronization Lifecycle (`embedding_sync.py`)

```mermaid
flowchart TD
  Pub["Menu Revision Published / Rollback / Availability Publish"] --> Enq["enqueue_embedding_sync_job (Supersede Older Queued Jobs)"]
  Man["Manual POST .../embedding-sync (Manager)"] --> Enq
  Chat["Customer Chat Lazy Recovery (BackgroundTasks)"] --> Enq
  Enq --> FP["compute_embedding_coverage (Active Non-Archived Items)"]
  FP --> Diff{"Missing or Stale Vectors?"}
  Diff -->|"No (e.g., Price/Availability-Only Edit)"| Done["No API Call — Already Synced"]
  Diff -->|"Yes"| Q["Insert embedding_sync_jobs (Partial Unique Dedupe, status=queued)"]
  Q --> Claim["Worker / BackgroundTask: FOR UPDATE SKIP LOCKED (90s Lease)"]
  Claim --> RevCheck{"current_published_revision_id == job.revision_id?"}
  RevCheck -->|"No"| Stale["Fail Job: stale_revision / superseded"]
  RevCheck -->|"Yes"| Emb["Generate Embeddings (gemini-embedding-001, Batch 50)"]
  Emb -->|"Transient Error"| Retry{"attempt_count < 4?"}
  Retry -->|"Yes"| Backoff["Requeue: min(120s, 15s * 2^(attempt-1))"]
  Retry -->|"No / Config Error"| Failed["Mark Job Failed + Record last_error"]
  Emb -->|"Success"| MidCheck{"Revision Still Current?"}
  MidCheck -->|"No"| Stale2["Discard Vectors: stale_revision_during_sync"]
  MidCheck -->|"Yes"| Persist["Upsert menu_item_embeddings + Prune Obsolete Vectors"]
  Persist --> Cov["Update Coverage Counts, latency_ms & Job Status"]
```

- **Read-Only Live Retrieval:** Ask Palate always calls `sync_menu_embeddings(..., batch_limit=0)` so customer chat requests **never block** waiting to embed new dishes. Missing vectors trigger asynchronous recovery via FastAPI `BackgroundTasks`.
- **Background Cap:** `run_embedding_sync_background` processes up to `6` batches (`300` items) per invocation; larger menus requeue seamlessly for the CLI worker loop (`ingestion_worker.py` polls 1 batch of `50` whenever no `IngestionJob` is pending).
- **Partial Unique Deduplication:** `uq_emb_sync_active_menu(menu_id, revision_id, embedding_model) WHERE status IN ('queued','running')` prevents duplicate concurrent jobs for the same published revision.
- **Observability:** `GET /api/v1/restaurants/{restaurant_id}/menus/{menu_id}/embedding-status` (`STAFF+`) returns `embedding_model`, `dimensions`, `total_eligible`, `valid_embeddings`, `missing_embeddings`, `stale_embeddings`, `pending_jobs`, `failed_jobs`, `last_synced_at`, `last_job_status`, `last_error`, and `last_latency_ms`.

---

## 8. Production RAG Pipeline — Ask Palate (Deep Dive)

Only **`adaptive_hybrid`** runs in production (`PALATE_AI_ARCHITECTURE=adaptive_hybrid`). The Phase 4A comparison modes (`full_context`, `structured`, `hybrid`, `adaptive_hybrid`) exist strictly for offline benchmarking under `experiments/`.

### 8.1 Exact 10-Stage Execution Flowchart

```mermaid
flowchart TD
  Q["Customer Query (<= 600 chars, optional client_request_id)"] --> S1["1. Lock conversation_sessions (FOR UPDATE) + Resolve Active Published Revision"]
  S1 --> S2["2. Check conversation_requests Replay (payload_hash + revision_id -> 409 on drift)"]
  S2 --> S3["3. Prompt Injection Regex Precheck (4 patterns -> refusal)"]
  S3 --> S4{"4. Deterministic Fastpath (fastpath.py)"}
  S4 -->|"remove / compare / budget / category / lookup / possible_match / ambiguous"| Pre["Skip LLM Intent Call"]
  S4 -->|"No Match (incl. 3a0798b browse/list bypass)"| S5["5. LLM Intent Extraction (4b_intent, no cache) + normalize_explicit_inr_budget"]
  S5 --> Clarify{"Injection or Needs Clarification?"}
  Clarify -->|"Yes"| EarlyOut["Return Refusal / Clarification Turn"]
  Clarify -->|"No"| S6["6. Merge Multi-Turn DiningPreferences + Apply Explicit Removals"]
  Pre --> S6
  S6 --> S7["7. Hard Constraint Pre-Filtering (BEFORE any scoring!)"]
  S7 --> Route{"Candidate Strategy"}
  Route -->|"direct / exact_compare"| DirectC["Deterministic Picks (<=3 or Exact 2-Item Compare)"]
  Route -->|"meal_plan or group+budget"| Opt["Group Meal Optimizer (max 8 items, diner headroom)"]
  Route -->|"default"| Hyb["Adaptive Hybrid Retrieval (Lexical + Conditional 0.65*Cos + 0.35*LexRank, Top 15)"]
  DirectC --> S8{"8. LLM Bypass or Generate Draft?"}
  Opt --> S8
  Hyb --> S8
  S8 -->|"LLM Error + Optimizer Picks"| OptFB["meal_optimizer_fallback"]
  S8 -->|"Draft Ready"| S9["9. Re-verify Published Revision (409 if changed mid-flight) + Deterministic Safety Validator"]
  OptFB --> S9
  S9 --> Comp["Compose Grounded Cards & Reply Text"]
  Comp --> S10["10. Persist Session (max 40 msgs) + Replay Record -> JSON or 3-Event Validated SSE"]
  S10 --> Lazy["Schedule Lazy Embedding Recovery (BackgroundTasks)"]
```

### 8.2 Multi-Turn Request Sequence Diagram

```mermaid
sequenceDiagram
  autonumber
  actor Diner
  participant PWA as "AskPalateView (/m/[slug])"
  participant API as "FastAPI /conversations"
  participant Svc as "ConversationalIntelligenceService"
  participant DB as "PostgreSQL 17"
  participant LLM as "Gemini / Groq Provider"

  Diner->>PWA: Send query ("Veg under 300 for 2")
  PWA->>API: POST /conversations/messages/stream (X-Palate-Session-Token, client_request_id)
  API->>Svc: send_message(message, client_request_id)
  Svc->>DB: SELECT conversation_sessions FOR UPDATE + Resolve Published Revision
  Svc->>DB: Check conversation_requests (idempotency replay)
  Svc->>Svc: Prompt injection precheck + fastpath.route()
  alt Fastpath miss
    Svc->>LLM: generate_structured(ExtractedTurnIntent, 4b_intent [no disk cache])
    LLM-->>Svc: Structured intent
  end
  Svc->>Svc: normalize_explicit_inr_budget() + merge_turn_preferences()
  Svc->>Svc: filter_eligible_items() (hard constraints BEFORE scoring)
  alt Semantic trigger met and vectors cached
    Svc->>LLM: embed_texts([query]) (read-only dish vectors)
    LLM-->>Svc: Query vector
  end
  Svc->>LLM: generate_structured(LLMRecommendationDraft, 4b_waiter_* [no disk cache])
  LLM-->>Svc: Proposed item IDs & selections
  Svc->>DB: Re-verify current_published_revision_id unchanged
  Svc->>Svc: validate_and_ground_recommendations() + compose_grounded_reply()
  Svc->>DB: Save messages (cap 40) + preferences + conversation_requests
  API-->>PWA: SSE event: status (validated)
  API-->>PWA: SSE event: validated_response (ConversationalTurnResponse JSON)
  API-->>PWA: SSE event: done
  API-)DB: BackgroundTasks lazy embedding sync check
```

### 8.3 Deterministic Fastpaths (`fastpath.py`)
When `architecture == "adaptive_hybrid"`, `fastpath.route()` handles 7 patterns without spending an LLM intent call:
1. **`remove`** — Explicit removal of budget/preference limits (`"remove the budget limit"`, `"clear the budget"`, `"forget the spending limit"`, `"no need for ... preference anymore"`).
2. **`compare`** — `"compare X and Y"`.
   *(Guard: if `prefs.group_size > 1`, skip fastpaths 3–7 so group planning runs properly.)*
3. **`budget`** — Exact cap queries (`"dishes under ₹200"`, `"options below 150"`).
4. **`category`** — Exact match against category or subcategory name.
5. **`lookup`** — Single exact normalized dish name match (handles `"price of ..."`, `"how much is ..."`, `"is X available"`, `"show me ..."`).
6. **`possible_match`** — Fuzzy ratio `>= 86` and length `>= 5` when no exact match exists.
7. **`ambiguous`** — Lookup phrase with no clean single match. **Commit `3a0798b` fix:** Browse/list queries containing `" all "`, `" items "`, `" dishes "`, or `" options "` return `None` to route through full hybrid RAG instead of stalling as ambiguous.

### 8.4 Hard-Constraint Pre-Filtering (`retrieval.py:filter_eligible_items`)
All hard constraints execute **strictly BEFORE** lexical or cosine scoring — neither vector similarity nor LLM output can ever override them:
- **Archived & Availability:** Excludes `is_archived == True` and `UNAVAILABLE`; excludes `UNKNOWN` when `prefs.require_confirmed_available == True`.
- **Mixed-Group Dietary Union:** If all diners specify dietary types, allows the union across diners (`veg` automatically permits `vegan`). If any diner is flexible (empty `dietary_types`), all dietary types remain eligible for that diner.
- **Explicit Exclusions:** Substring check against normalized name, category, subcategory, description, and ingredients.
- **Strict Allergen Safety (12 Canonical Families):** If `prefs.allergens_to_avoid` is non-empty, items with **`allergen_info.status == "unknown"` are strictly excluded**, as well as any item declaring a matching allergen.
- **Integer Minor-Unit Budget:** Uses `multiplier = 1` for `JPY`, `100` for all other currencies (`INR`, `USD`, etc.). For `per_person` scope, multiplies by `prefs.group_size`. Items with unknown price (`None`) are excluded under an active budget.

### 8.5 Exact Lexical + Semantic Hybrid Scoring (`retrieval.py:retrieve_candidates`)
1. **Query Token Expansion (`expand_query_tokens`):**
   - NFKC Unicode normalization + stopword removal + lightweight stemming (`ies→y`, `es`, `s`).
   - Expands multi-word and single-word `_FOOD_SYNONYMS` (e.g., `tea`/`chai`, `refreshing`, `mocktail`, `dessert`, `starter`, `spicy`, `lighter`, `breakfast`, `south indian`, `north indian`, `fried`, `milk`/`dairy`).
2. **Lexical Scoring (`lexical_score`):**
   - `+3.0` if token appears in dish `original_name` / `normalised_name`
   - `+2.5` if token appears in `category` / `subcategory`
   - `+1.5` if token appears in `description` / `ingredients`
   - `+1.8 * (fuzz.partial_ratio / 100.0)` when `len(tok) >= 4` and best partial ratio `>= 78`
   - Sorted by `(-lex_score, min_price_minor)`. `lex_top` holds the top `15` (`top_k=15`).
3. **Conditional Semantic Trigger:**
   Runs vector retrieval when `architecture == "hybrid"` OR (`adaptive_hybrid` AND `(bool(prefs.taste_preferences) OR max_lex < 2.5 OR len(lex_top) < min(3, len(eligible)))`).
4. **Combined Ranking Formula:**
   ```text
   lex_rank_score(item) = max(0.0, 1.0 - rank_index * 0.05)   # rank_index in lex_top
   combined_score(item) = 0.65 * cosine_similarity(q_vec, item_vec)
                        + 0.35 * lex_rank_score(item)         # (0.0 in pure "hybrid" mode)
   ```
5. **Graceful Retrieval Fallback Strategy Tags:**
   - `lexical_fastpath` — semantic trigger not needed
   - `lexical_index_pending` — `0` eligible dishes currently have cached vectors
   - `partial_semantic_fallback` — some (not all) eligible dishes have cached vectors
   - `combined` / `semantic_fallback` / `semantic` — full coverage vector + lexical scoring
   - `lexical_fallback_on_emb_error` — Gemini embedding API raised `ProviderUnavailableError`

### 8.6 Group Meal Optimizer (`optimizer.py`)
For `meal_plan` or group+budget requests, `optimize_group_meal()` selects up to `max_items = 8` priced items, reserves minimum budget headroom for remaining diners, prefers category diversity and non-combo base items first, respects per-diner dietary constraints, and assigns each pick to a specific diner label (`Diner 1`, `Diner 2`, ...). If the LLM fails during generation, the pipeline gracefully degrades to `meal_optimizer_fallback`.

### 8.7 Deterministic Safety Validator & Validated-Only SSE (`validator.py`)
- **Prompt Injection Defense:** Regex precheck blocks `ignore previous instructions`, `reveal system prompt/api key/secret/password`, `act as developer/admin/system`, and `override price/budget/safety/dietary`.
- **Authoritative Selection & Price Validation:** Computes every price in integer minor units (`calculate_selection_unit_minor`), rejecting: `invented_dish`, `invalid_quantity`, `unavailable_dish`, `dietary_violation`, `exclusion_violation`, `unknown_allergen_risk`, `allergen_violation`, invalid/missing/duplicate variants, add-ons, or combo options, and unknown prices under an active budget.
- **Unsafe Allergen Claim Stripping:** Strips phrases matching `peanut-free`, `nut-free`, `gluten-free`, `dairy-free`, `soy-free`, `egg-free`, `shellfish-free`, `allergen-free`, `100% safe`, `guaranteed safe`.
- **Budget Greedy Repair & Final Audit:** Trims over-budget recommendations and runs an independent `final_violations` check before returning.
- **Mid-Flight Revision Re-Check:** Re-reads `current_published_revision_id` before finalizing; returns HTTP `409` if the restaurant published a new menu mid-request.
- **Validated-Only 3-Event SSE (`/messages/stream`):** Validation completes *before* any content leaves the server, emitting:
  1. `event: status` (`validated`)
  2. `event: validated_response` (`ConversationalTurnResponse` JSON)
  3. `event: done`
  Raw unvalidated LLM tokens are **never** streamed to diners.

### 8.8 Offline Phase 4A Evaluation Harness
`experiments/` contains offline comparison scripts comparing `full_context`, `structured`, `hybrid`, and `adaptive_hybrid` architectures (never used in production request serving).

---

## 9. AI Menu Studio & Voice Dictation Pipeline

### 9.1 AI Menu Studio (`backend/app/services/studio/engine.py`, `frontend/src/app/dashboard/studio/page.tsx`)
- **Access & Persistence:** Requires `MANAGER+`; sessions persisted in `menu_studio_sessions` scoped to `(restaurant_id, user_id, status='active')`.
- **10 Supported `StudioIntentOp` Actions:** `create_item`, `update_price`, `bulk_price_adjust`, `change_availability`, `rename_item`, `move_category`, `edit_variants`, `update_details`, `archive_item`, `restore_item`.
- **Two-Phase Safe Workflow:**
  1. LLM outputs `StudioOperationPlan` (currency strings coerced, null lists normalized).
  2. Deterministic compiler builds typed `ManualUpdateOp` + `StudioDiffItem` before/after preview via in-memory dry-run (`apply_manual_operations`).
  3. Saved as `pending_proposal` (zero DB menu mutation yet).
  4. Owner clicks **Approve & Apply** (optimistic concurrency on `base_revision_number`, `409` on drift, logs `studio_proposal_applied`) or **Reject**.
- **Allergen Safety:** `create_item` defaults missing allergens strictly to `AllergenStatus.UNKNOWN` (never `none_declared`).
- **Studio File Ingest:** `POST .../studio/sessions/{id}/ingest` supports `create_new`, `merge_update`, and `full_replacement`.

### 9.2 Voice Dictation & Speech-to-Text (Including Local Audio Fixes)
- **Endpoint:** `POST /api/v1/audio/transcribe` (Bearer JWT, rate-limited `30/min` per `user_id`, zero disk/DB retention — audio exists strictly in memory during the request).
- **Provider:** `GroqWhisperProvider` (`whisper-large-v3-turbo`, `response_format="verbose_json"`, `temperature="0"`, `20s` timeout). Allowed extensions: `.webm`, `.mp4`, `.m4a`, `.ogg`, `.opus`, `.wav`, `.mp3`, `.mpeg` (max **5 MB**, bounded `file.read(_MAX_AUDIO_BYTES + 1)` returning HTTP `413` if exceeded).
- **Key Root Causes Identified & Fixed Locally (2026-12-24):**
  1. **Whisper Prompt Leakage Fixed (`audio.py`, `stt_provider.py`):** Previously passed a hardcoded prose prompt (`"Restaurant menu items, Indian dishes like Masala Dosa..."`), causing Whisper to hallucinate `"Indian dishes like this."` on quiet/truncated Bluetooth audio. Removed the prose prompt, added `temperature="0"`, and added degenerate-segment filtering (`compression_ratio >= 1.8`, `avg_logprob < -1.0`, punctuation-only text). Verified live against Groq Whisper with spoken audio `"Add dosa for 5 rupees."` → **`"Add dosa for ₹5."`** in **468 ms**.
  2. **Windows 11 Bluetooth HFP Support (`VoiceDictationButton.tsx`):** Added `echoCancellation: false` / `noiseSuppression: true` / `autoGainControl: true`, a **350 ms A2DP→HFP settle warmup** for Bluetooth headsets (e.g., `boAt Airdopes Flex 454`), and active `track.label` display in the recording bar.
  3. **Browser Audio Graph & Device Management (`VoiceDictationButton.tsx`, `studio/page.tsx`):**
     - Added `useAudioInputDevices()` (`enumerateDevices()`, `devicechange` listener, `localStorage` persistence `palate_mic_device_id`, automatic stale-ID fallback with warning) and `#studio-mic-device` dropdown; renamed language selector labels to `Lang: Auto / English / Hindi / Kannada`.
     - Resumed `AudioContext` on start and connected `src -> analyser(fftSize=256) -> silentGain(gain=0) -> ctx.destination` (zero audible feedback) with Bluetooth-safe low-frequency bins and time-domain RMS silence gating.
     - Added `'requesting'` state, `track.onended` disconnect recovery, `MediaRecorder.onerror`, 0-byte blob error reporting, MIME-derived file extension, StrictMode-safe `maxSeconds` auto-stop, and 30s `AbortController` fetch timeout.
     - Offloaded synchronous `httpx.post` to `asyncio.to_thread` in `audio.py` and added clear error mapping for timeout, HTTP 429, and HTTP 400.
  4. **Docs & Tests:** See [AUDIO_IMPLEMENTATION_COMPARISON.md](testing/AUDIO_IMPLEMENTATION_COMPARISON.md), [AUDIO_FUNCTIONALITY_AUDIT.md](testing/AUDIO_FUNCTIONALITY_AUDIT.md), [AUDIO_FIX_REPORT.md](testing/AUDIO_FIX_REPORT.md), [test_audio_stt.py](../tests/test_audio_stt.py), and [audio-dictation.spec.ts](../frontend/tests/audio-dictation.spec.ts).

---

## 10. Operations: Environment Variables, Local Dev, Testing & Deployment

### 10.1 Environment Variable Catalog (Names Only — Never Commit Secrets)
| Category | Variable Names |
|---|---|
| **Core & Security** | `PALATE_ENV`, `PALATE_ENABLE_DEV_AUTH`, `PALATE_STAGING_PROXY_TOKEN`, `PALATE_CORS_ORIGINS`, `PALATE_TRUST_PROXY_HEADERS`, `PORT`, `PYTHON_VERSION` |
| **AI & Speech** | `GEMINI_API_KEY`, `GEMINI_MODEL` (`gemini-2.5-flash`), `GROQ_API_KEY`, `GROQ_MODEL_NAME` (`openai/gpt-oss-20b`), `PALATE_AI_ARCHITECTURE` (`adaptive_hybrid`) |
| **Database** | `DATABASE_URL`, `TEST_DATABASE_URL`, `HOSTED_DATABASE_URL`, `DATABASE_ECHO`, `DATABASE_POOL_SIZE` (`5`; Render `2`), `DATABASE_MAX_OVERFLOW` (`10`; Render `1`), `PGSSLROOTCERT`, `ALLOW_HOSTED_TEST_DB`, `RUN_CLOUD_TESTS` |
| **Supabase** | `SUPABASE_PROJECT_REF`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_STORAGE_BUCKET` (`menu-uploads`) |
| **Storage, Limits & Rate Limits** | `PALATE_STORAGE_BACKEND`, `PALATE_LOCAL_STORAGE_DIR`, `PALATE_CACHE_DIR`, `PALATE_MAX_UPLOAD_FILES`, `PALATE_MAX_IMAGE_SIZE_MB`, `PALATE_MAX_RETRIES`, `PALATE_RATE_LIMIT_INGEST_PER_MIN`, `PALATE_RATE_LIMIT_CHAT_PER_MIN` |
| **Frontend & Cloudflare** | `NEXT_PUBLIC_PALATE_STAGING`, `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `PALATE_LAN_IP`, `PLAYWRIGHT_BASE_URL`, `PALATE_STAGING_API_ORIGIN`, `PALATE_STAGING_PUBLIC_ORIGIN`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `PALATE_DEPLOY_CLOUDFLARE` |

### 10.2 Local Development Quickstart (Windows / WSL & macOS)
- **PostgreSQL:** `127.0.0.1:5432`, databases `palate_dev` and `palate_test` (role `palate_app`), migrated via `alembic upgrade head` (`0006_r3_studio_emb`).
- **Backend API:** `uvicorn backend.app.api.main:app --host 127.0.0.1 --port 8000 --reload` (set `PALATE_ENABLE_DEV_AUTH=true` for passwordless dev login as `owner@cafestories.local`).
- **Background Worker:** `python -m backend.app.workers.ingestion_worker`
- **Frontend:** `cd frontend && npx next dev --webpack --hostname 127.0.0.1 --port 3000` (`--webpack` required for Serwist compatibility with Next.js 16.5.1).
- **Seed Sample Restaurant:** `python -m scripts.seed_mobile_preview` (`cafe-stories-dev`).

### 10.3 Deployment Topology & CI/CD
| Tier | Local | Staging | Production Target |
|---|---|---|---|
| **Frontend / Edge** | `next dev` / `next start` (`:3000`) | Cloudflare Workers Free + OpenNext `1.21.0` | Cloudflare Workers (paid if >100k req/day or 10 ms CPU) |
| **Backend API** | `uvicorn` (`:8000`) | Render Free (`512 MB` RAM, sleeps after 15 min idle, `scripts/start_staging.py`) | Always-on API + distributed rate limiter |
| **Database** | Local PG 17 (`palate_dev`/`palate_test`) | Supabase Free (Mumbai `ap-south-1`, PG 17) | Supabase Pro / dedicated PG with `verify-full` TLS |
| **Storage** | `LocalObjectStorage` (`.storage/`) | Supabase private bucket `menu-uploads` | Private bucket + signed CDN URLs |
| **Worker** | Local Python process | Operator-hosted CLI worker during test windows | Dedicated worker or scheduled trigger |

**GitHub Actions (`.github/workflows/ci.yml`):**
1. **`backend-and-frontend`:** Spins up `postgres:17`, runs `alembic upgrade head`, `pytest -v`, `npm ci`, `npm run lint`, `npm run build`, boots API + worker + Next.js, runs `npx playwright test`.
2. **`cloudflare-build`:** Builds OpenNext Workers bundle (`NEXT_PUBLIC_PALATE_STAGING=true`), runs `staging-gateway.test.mjs`, local `wrangler dev` smoke test, and `wrangler deploy --dry-run` enforcing bundle size `<= 65536 KiB`.
3. **`deploy-cloudflare-staging`:** Deploys to `cloudflare-staging` environment via `wrangler deploy --keep-vars` when `PALATE_DEPLOY_CLOUDFLARE == 'true'`.

### 10.4 Verification Suites
- **Backend pytest (`tests/`):** 23 test files covering ingestion, update engine, DB persistence, API RBAC, conversational intelligence, safety validator, embeddings sync, AI Menu Studio, and audio/STT (`tests/test_audio_stt.py`, `tests/test_r3_studio_and_voice.py`).
- **Frontend Playwright (`frontend/tests/`):** 8 E2E specs covering auth/onboarding, ingestion/review, menu editor/publish, tables/QR, customer PWA, Ask Palate UI, AI Menu Studio, and voice dictation (`audio-dictation.spec.ts`).

### 10.5 Related Documentation
- [Product Requirements Document](PRD.md)
- [System Architecture](architecture/SYSTEM_ARCHITECTURE.md)
- [Database Architecture](architecture/DATABASE_ARCHITECTURE.md)
- [AI, Embedding & RAG Architecture](architecture/AI_AND_RAG_ARCHITECTURE.md)
- [User Flows](architecture/USER_FLOWS.md)
- [Audio Implementation Comparison](testing/AUDIO_IMPLEMENTATION_COMPARISON.md)
- [Audio Functionality Audit](testing/AUDIO_FUNCTIONALITY_AUDIT.md)
- [Audio Fix Report](testing/AUDIO_FIX_REPORT.md)
