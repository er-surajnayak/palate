# PALATE
## Product Requirements Document
### Complete Product, Functional, Technical and Architecture Specification

> **Document Provenance & Git Baseline (Audited 2026-12-24)**
> - **Repository:** `https://github.com/er-surajnayak/palate`
> - **Upstream `origin/main`:** `67717d5cfceab60a1f139348eab10841e88e5c28` (2 commits ahead of local `main` `d04e4af`: `3a0798b` hybrid RAG browse/list routing and `67717d5` Gemini primary for customer Ask Palate chat while keeping Groq for Studio & Whisper).
> - **Current Local Branch (Preserved):** `feature/palate-dashboard-visual-redesign` (`HEAD d092810` from `step2/platform-stabilization` — adds migration `0007_step2_stabilization_security.py`, security/RBAC/upload/rate-limit hardening, and `/reset-password` — plus uncommitted Iteration 2 charcoal/black dashboard visual redesign).
> - **Authoritative Source Rule:** Every feature, endpoint, table, model, and benchmark below is grounded strictly in repository source code and verified test logs. Differences between `origin/main` (`67717d5`) and the preserved local branch (`d092810`) are flagged explicitly.
> - **Companion Deep-Dives:** [System Architecture](architecture/SYSTEM_ARCHITECTURE.md) · [Database Architecture](architecture/DATABASE_ARCHITECTURE.md) · [AI & RAG Architecture](architecture/AI_AND_RAG_ARCHITECTURE.md) · [User Flows](architecture/USER_FLOWS.md)

---

## 1. Executive Summary

**Palate** (by NayakLabs) is an AI-powered conversational restaurant menu management and mobile-first digital dining SaaS platform. Restaurants struggle with static PDF menus, error-prone manual menu updates, fragmented modifier/allergen tracking, and diners who want instant answers to dietary, budget, and group-meal questions without waiting for staff.

Palate solves these problems through **two tightly coupled, CSS- and auth-isolated product experiences** powered by a single FastAPI v1 backend and PostgreSQL 17 authoritative JSONB snapshot engine:

1. **Restaurant Management Platform (`/dashboard/*`):** Multi-tenant workspace for restaurant owners, managers, and staff featuring universal multimodal menu ingestion (images via Gemini Vision, digital/scanned/mixed PDFs, CSV, Excel, JSON, and manual operations), intelligent change-set diffing and conflict resolution, immutable revision history with one-click non-destructive rollback, permanent table-specific QR code generation and printable A4 PDF table cards, privacy-conscious QR engagement analytics, and the **AI Menu Studio** (conversational menu creation/editing with Groq Whisper voice dictation and before/after dry-run previews).
2. **Customer-Facing Digital Dining PWA (`/m/[slug]`):** Zero-install, offline-capable mobile web app accessed by scanning a restaurant or table QR code. Offers fast search, category/dietary/budget/availability filtering, detailed dish sheets with variants/add-ons/combos, deterministic minor-unit pricing and meal shortlists, dark mode, and **Ask Palate** — a safety-validated conversational dining assistant running an adaptive hybrid RAG pipeline with deterministic hard-constraint filtering and zero hallucinated dishes, prices, or allergen guarantees.

---

## 2. Product Vision and Objectives

- **Vision:** Become the intelligent operating layer between a restaurant's menu data and every diner's dining decision — turning static menus into safe, structured, conversational, and continuously current digital experiences.
- **Mission:** Give restaurants effortless menu digitization and editing with auditable publication safety, while giving diners instant, trustworthy, personalized guidance grounded strictly in live published menu data.
- **Business Objectives:**
  - Eliminate manual re-entry bottlenecks during restaurant onboarding via multimodal AI + deterministic spreadsheet ingestion.
  - Prevent costly pricing, availability, and allergen mistakes through immutable revisions, human review gates, and deterministic validation.
  - Keep staging and early-pilot infrastructure within free-tier cloud budgets (Cloudflare Workers Free, Render Free, Supabase Free, Gemini/Groq free tiers).
- **User Objectives:**
  - **Operators:** Go from raw menu photo/PDF/CSV to published, QR-linked digital menu in minutes, update live availability in one click without leaking draft edits, and inspect table-level QR engagement.
  - **Diners:** Browse menus instantaneously (even offline), filter by diet/budget, build accurate shortlists with variants/add-ons/combos, and ask natural-language group/dietary questions with deterministic safety guarantees.
- **Non-Functional Objectives & Supported Targets:**
  - Token efficiency: `>=90%` reduction vs. full-context prompting (*achieved in Phase 4A.1 benchmark: `93.7%` reduction*).
  - Allergen & price safety: `0` final safety/budget violations on deterministic validator audit (*achieved across Phase 4A.1, Phase 5C, and pytest suites*).
  - Menu publish latency: `<500 ms` excluding async embedding sync (*measured locally at `15.19 ms`*).
  - Live conversational Ask Palate latency target: `<3s` median / `<6s` P95 (*not yet consistently met on live uncached Gemini calls — see Section 12*).

---

## 3. User Personas and Roles

Palate enforces a strict 3-tier restaurant-scoped RBAC hierarchy (`ROLE_LEVEL` in `backend/app/auth/dependencies.py`, backed by DB `CHECK` constraint `ck_restaurant_memberships_role` in local migration `0007`): **`staff` (1) < `manager` (2) < `owner` (3)**.

> **Internal Platform Admin Status:** Palate currently has **no** separate platform/super-admin role or `/admin` dashboard route. `/dashboard` serves as the restaurant operator portal.

| Persona / Role | Responsibilities & Primary Use Cases | Key Permissions | Primary Screens |
|---|---|---|---|
| **Restaurant Owner** (`owner`, Level 3) | Workspace creation, branding, profile, team role governance, full menu & QR oversight | All `manager` permissions + `PATCH /restaurants/{id}`, `PATCH/DELETE /memberships/{mid}` (blocks demoting/removing the last remaining owner) | `/dashboard`, `/restaurants`, `/profile`, `/settings`, all menu/table/QR/analytics routes |
| **Restaurant Manager** (`manager`, Level 2) | Menu digitization, AI Menu Studio edits, voice dictation, change-set conflict resolution, publishing/rollback, table management, logo/cover uploads | All `staff` permissions + create menus, upload assets, run all 11 manual menu ops, review/publish/rollback, trigger embedding sync, ingestion upload/resume/cancel, change-set preview/approve/resolve/apply, table CRUD/bulk, AI Menu Studio | `/dashboard/studio`, `/import`, `/menu`, `/review`, `/revisions`, `/tables`, `/qr`, `/analytics` |
| **Restaurant Staff** (`staff`, Level 1) | Front-of-house availability toggling (86-ing sold-out dishes), viewing live/draft menus, viewing tables/QRs/analytics | Read-only access to restaurant, menus, revisions, audit logs, embedding status, jobs, change sets, tables, QR downloads, analytics; write restricted **strictly** to `ChangeAvailabilityOp` and scoped live availability publish | `/dashboard`, `/menu` (availability), `/revisions`, `/tables`, `/qr`, `/analytics` |
| **Restaurant Customer** (Anonymous) | Scan QR, browse/filter menu, view allergens & modifiers, build shortlist, chat with Ask Palate | Public published-only menu/assets/table resolution, deduplicated `qr_landing`/`menu_view` event emission, session-token-scoped Ask Palate conversations (24h TTL) | `/m/[slug]` |

**Tenant Isolation:** Every restaurant query filters strictly by `restaurant_id` derived from verified membership (`require_restaurant_role`), sets transaction-local `app.current_restaurant_id`, enforces composite tenant FKs (local migration `0007`), and isolates storage keys under `restaurants/{restaurant_id}/{uuid}_{filename}`. AI Menu Studio sessions are further isolated per `user_id`.

---

## 4. Complete Feature Inventory

Statuses strictly reflect actual repository evidence: **`Implemented and verified`**, **`Implemented but not fully verified`**, **`Partially implemented`**, or **`Planned`**.

### 4.1 Restaurant Management
| Feature | Status | Evidence & Notes |
|---|---|---|
| Email/password auth, refresh, logout | Implemented and verified | `routers/auth.py`, `AuthContext.tsx`; local dev RS256 isolated behind `PALATE_ENV=local` |
| Password recovery completion | Implemented but not fully verified | `/reset-password` route + `POST /auth/reset-password` added in `d092810`; lacks dedicated E2E spec & live SMTP exceeds 2/hr free cap |
| Google OAuth | Implemented but not fully verified | `GET /auth/google-url` origin-allowlisted; requires Supabase Google provider config for live check |
| Restaurant onboarding & switching | Implemented and verified | `POST/GET /restaurants`, `/dashboard/restaurants`, sidebar switchers |
| Restaurant profile, branding, hours, logo/cover | Implemented and verified | `PATCH /restaurants/{id}`, `POST/DELETE .../assets/{logo|cover}`, `/dashboard/profile` |
| Team membership role update & removal | Implemented but not fully verified | `PATCH/DELETE /memberships/{mid}` added in `d092810` (last-owner protected); no email invitation workflow yet |
| Multiple menus per restaurant | Implemented and verified | `POST/GET .../menus`, sidebar menu selector, `?menu=` public query param |
| Immutable menu revisions, review, publish & rollback | Implemented and verified | `MenuLifecycleService`, `/dashboard/revisions`, audit trail |
| Multi-outlet / chain org hierarchy | Planned | Not yet implemented (each restaurant is an independent tenant) |

### 4.2 Menu Management
| Feature | Status | Evidence & Notes |
|---|---|---|
| Categories & subcategories | Implemented and verified | Canonical `RestaurantMenu` hierarchy; created implicitly by item ops/import (no standalone category rename/delete endpoint yet) |
| Items, price variants, add-ons & combos | Implemented and verified | 5-tab editor in `/dashboard/menu`, full Pydantic validation (`Decimal` prices, unknown vs free add-on deltas) |
| Dietary tags (`veg`/`non_veg`/`egg`/`vegan`/`jain`/`unknown`) | Implemented and verified | Manual creation defaults to `unknown` (never assumed veg) |
| Allergen disclosure (`unknown`/`stated`/`none_declared`) | Implemented and verified | Explicit status; missing allergens stay `unknown` |
| Live availability & scoped publish | Implemented and verified | `POST .../availability/publish` pushes only availability changes without leaking pending drafts |
| Archive/restore, search & filters | Implemented and verified | `archive_item`/`restore_item` ops, client/server search & dietary filters |
| Optimistic concurrency (`409` retention) | Implemented and verified | Tested by Playwright (`menu-editor-and-publish.spec.ts`) & pytest |
| Scheduled menu activation (time-based) | Planned | Not yet implemented |

### 4.3 Menu Ingestion
| Feature | Status | Evidence & Notes |
|---|---|---|
| Image upload (JPG/PNG/WEBP) via Gemini Vision | Implemented but not fully verified | `ImageMenuAdapter` + `GeminiMenuExtractor` (`v3`); unit/cache tested; Render staging currently lacks `GEMINI_API_KEY` |
| PDF upload (text, scanned & mixed) via PyMuPDF | Implemented and verified | Adaptive per-page routing (`>=40` text chars -> regex; else 150 DPI -> Gemini Vision) |
| CSV & Excel (`.xlsx`) import + column mapping resume | Implemented and verified | `TabularMenuAdapter` (`utf-8-sig`/`latin-1`, `openpyxl`), `needs_review` → `POST .../resume` |
| JSON import & typed manual item creation | Implemented and verified | `JsonMenuAdapter` (forces `EXTRACTION_GENERATED`), 11 `ManualUpdateOp` types |
| Duplicate detection & ambiguity flags | Implemented and verified | `merger.py` (`0.88` fuzzy + 43 qualifier tokens), never auto-merges |
| Change-set generation (`create_new`, `merge_update`, `full_replacement`) | Implemented and verified | `comparator.py`, `change_applier.py`, idempotent & atomic apply |
| Review & conflict resolution UI | Implemented and verified | `/dashboard/review`, `select_existing` / `create_distinct` / `reject` |
| Ingestion job cancel endpoint | Partially implemented | `POST .../ingestion-jobs/{jid}/cancel` exists in backend; Cancel button not yet wired in `/dashboard/import` |

### 4.4 AI Menu Studio
| Feature | Status | Evidence & Notes |
|---|---|---|
| Conversational creation, edits & bulk price/availability adjustments | Implemented but not fully verified | 10 `StudioIntentOp` types in `studio/engine.py`; live Groq smoke measured `575 ms`, E2E spec mocks LLM |
| Before/after dry-run diff preview & approval/reject | Implemented and verified | `pending_proposal`, `apply`/`reject`, optimistic concurrency `409` |
| Session history & user isolation | Implemented and verified | `menu_studio_sessions` scoped to `(restaurant_id, user_id)` |
| File/camera ingestion inside Studio | Implemented and verified | `POST .../studio/sessions/{id}/ingest` (runs inline for non-vision or when Gemini key set; async otherwise) |
| Allergen safety guard | Implemented and verified | Defaults missing allergens strictly to `UNKNOWN` |
| Studio edit ops for add-ons/combos/`none_declared` | Planned | Supported in manual editor & schema, not yet exposed as `StudioIntentOp` actions |

### 4.5 Customer Experience (`/m/[slug]`)
| Feature | Status | Evidence & Notes |
|---|---|---|
| Public digital menu, slug & QR entry (`?menu=`, `?t=`, `?table=`) | Implemented and verified | Active table badge, amber warning fallback for inactive/archived/invalid codes |
| Search, category chips, dietary/budget/available filters | Implemented and verified | Deterministic client-side filtering; works offline |
| Dish detail sheet (variants, add-ons, combos, allergens) | Implemented and verified | Keyed by `item_id`, blocks unavailable adds, minor-unit math |
| Deterministic shortlist & live menu reconciliation | Implemented and verified | `localStorage` scoped per `slug:menuId`; warns on deleted/price-changed/unavailable items |
| Dark mode & responsive mobile design | Implemented and verified | Tailwind v4 `@custom-variant dark`, warm ivory/espresso tokens, verified `390×844` |
| Offline PWA (`Serwist` `/sw.js` + `localStorage` fallback) | Implemented and verified | `NetworkFirst` public menus, `NetworkOnly` auth/chat/dashboard, tested in Playwright; physical iOS Safari test pending |
| Cart submission, ordering, payments, KDS, loyalty | Planned | Explicitly out of scope for current phase (shortlist is decision-only) |

### 4.6 Ask Palate (Conversational AI)
| Feature | Status | Evidence & Notes |
|---|---|---|
| Natural-language queries, comparisons & budget queries | Implemented and verified | Deterministic fastpaths + adaptive hybrid RAG (`0.65*cos + 0.35*lex_rank`) |
| Group meal suggestions & multi-diner optimizer | Implemented and verified | `optimizer.py` (max 8 items, headroom reservation, `meal_optimizer_fallback`) |
| Dietary, exclusion & allergen safety enforcement | Implemented and verified | 12 allergen families + strict unknown-allergen exclusion + unsafe claim scrubber |
| Multi-turn context, explicit removal & session persistence | Implemented and verified | `conversation_sessions` (24h TTL, 40-msg cap) + `conversation_requests` replay |
| Validated SSE streaming & lazy session creation | Implemented and verified | Emits `status`, `validated_response`, `done` only after validation (zero raw LLM tokens) |
| Clarification, retry (`client_request_id`) & `410`/`404` recovery | Implemented and verified | Tested in `ask-palate-ui.spec.ts` and pytest |
| Customer voice input inside Ask Palate | Planned | Voice dictation is currently owner-facing in AI Menu Studio only |

### 4.7 Voice Dictation
| Feature | Status | Evidence & Notes |
|---|---|---|
| Audio recording (`MediaRecorder`), live waveform & 60s cap | Implemented but not fully verified | `VoiceDictationButton.tsx`; appends to composer (never auto-submits); physical mobile mic test pending |
| Speech transcription (Groq Whisper `whisper-large-v3-turbo`) | Implemented and verified | `POST /api/v1/audio/transcribe`, `auto`/`en`/`hi`/`kn`, zero-retention in-memory |

### 4.8 Analytics & QR Management
| Feature | Status | Evidence & Notes |
|---|---|---|
| Permanent table IDs (`tbl_<10 hex>`), bulk CRUD & archive/restore | Implemented and verified | `/dashboard/tables`, immutable `public_code` preserved across renames |
| QR customization, WCAG 3.0:1 contrast check & PNG/SVG/ZIP/PDF export | Implemented and verified | `qr_service.py` (PyMuPDF A4 2×2 cards, `<=18%` Error-H center logo) |
| Privacy-conscious QR engagement analytics | Implemented and verified | `qr_visit_events` (no cookies/PII/IP), 15-min dedup, 7/30/90d window, trend chart & attribution bars |
| Order/revenue/kitchen/inventory analytics | Planned | Not applicable until transactional ordering exists |

---

## 5. User Flows Overview

All **16 end-to-end Mermaid flows** (exact routes, API calls, DB tables, and error/recovery branches) live in **[docs/architecture/USER_FLOWS.md](architecture/USER_FLOWS.md)**.

```mermaid
flowchart LR
  Onb["1-2. Auth, Restaurant & Menu Onboarding"] --> Ing["3-4. Multimodal Import & AI/CSV Extraction"]
  Ing --> Rev["5. Review, Diff & Conflict Resolution"]
  Rev --> Pub["6. Immutable Publish & Embedding Sync"]
  Pub --> QR["16. Permanent Table QR & Analytics"]
  QR --> Diner["7-9. Customer Scan, Filter & Shortlist (/m/[slug])"]
  Diner --> Ask["10-12. Ask Palate Multi-Turn RAG & Group Optimizer"]
  Onb --> Studio["13-14. AI Menu Studio & Voice Dictation"]
  Studio --> Rev
  Pub --> Roll["15. Revision History & Non-Destructive Rollback"]
```

---

## 6. System Architecture Summary

Detailed diagrams, component versions, Serwist caching rules, middleware stack, and deployment topology are documented in **[docs/architecture/SYSTEM_ARCHITECTURE.md](architecture/SYSTEM_ARCHITECTURE.md)**.

- **Frontend:** Next.js `16.5.1` (App Router, `--webpack`), React `19.3.1`, TypeScript strict, TanStack Query, React Hook Form + Zod, IBM Carbon (dashboard only, visually redesigned with high-contrast charcoal/black `#0D0D0D`/`#1C1C1C` + Palate Orange `#FF954F` + Space Grotesk on the current branch), Tailwind v4 + Framer Motion + Serwist PWA (`/m/[slug]` only).
- **Backend:** FastAPI v1 (84 total endpoints across `main.py` + 11 routers), SQLAlchemy 2.0 + Psycopg 3, Pydantic v2, PostgreSQL-backed async worker (`FOR UPDATE SKIP LOCKED`), private `ObjectStorage` abstraction.
- **Data Plane:** Supabase PostgreSQL 17 (`ap-south-1`), Supabase Auth (JWKS `RS256`/`ES256`), Supabase Storage (private `menu-uploads`).

---

## 7. Database & Menu Snapshot Architecture Summary

Full 16-table ER diagram, column/FK/index inventory, migration lineage (`0001`–`0007`), and RLS posture are documented in **[docs/architecture/DATABASE_ARCHITECTURE.md](architecture/DATABASE_ARCHITECTURE.md)**.

- **Single Source of Truth:** Immutable `menu_revisions.snapshot` JSONB (`RestaurantMenu`, `schema_version="1.4"`), SHA-256 `content_hash`, independent `current_draft_revision_id` and `current_published_revision_id` pointers, transactional `menu_item_index` projection, `FOR UPDATE` optimistic concurrency (`409 Conflict`), idempotent change-set/ingestion/conversation replay records, scoped live availability publish, and non-destructive rollback.
- **Tenant Integrity:** RLS deny-all enabled across all 16 tables (zero permissive PostgREST policies), plus 7 composite tenant FKs, role `CHECK` constraint, and menu-scoped ingestion idempotency in local migration `0007`.

---

## 8. AI, Embedding & RAG Architecture Summary

Complete provider specs, embedding fingerprint rules, Mermaid diagrams, and exact 10-stage RAG execution order are documented in **[docs/architecture/AI_AND_RAG_ARCHITECTURE.md](architecture/AI_AND_RAG_ARCHITECTURE.md)**.

- **Provider Split (`origin/main` `67717d5`):** Gemini `2.5 Flash` for vision extraction + customer Ask Palate chat (Groq fallback); Groq `openai/gpt-oss-20b` for AI Menu Studio planning (Gemini fallback); Gemini `gemini-embedding-001` (3072-dim JSONB) for dish/query vectors; Groq `whisper-large-v3-turbo` for voice dictation STT. *(On preserved local branch `d092810`, `conversations.py` still checks `GROQ_API_KEY` before `GEMINI_API_KEY`.)*
- **Dish-Level Embeddings:** One semantic vector per active dish (never arbitrary PDF chunks). Fingerprint hashes name, category, subcategory, dietary type, description, and ingredients — **price-only and availability-only edits skip embedding regeneration**.
- **Adaptive Hybrid RAG (`adaptive_hybrid`):** Session lock → replay check → prompt-injection precheck → 7 deterministic fastpaths *(including `3a0798b` browse/list bypass)* → intent extraction + minor-unit budget normalization → multi-turn preference merge → hard-constraint filtering (incl. 12 allergen families + unknown-allergen exclusion) → direct/optimizer/hybrid retrieval (`0.65*cos + 0.35*lex_rank`, top-15) → grounded LLM draft → mid-flight revision recheck (`409`) → deterministic safety validator & composer → validated-only 3-event SSE response + lazy embedding recovery.

---

## 9. Complete Grouped API Specification (84 Endpoints)

> Authoritative machine-readable schema: [frontend/openapi.json](../frontend/openapi.json) (`frontend/src/lib/api-types.ts`, 84/84 operations synced). `RL` = 60-second sliding-window rate limit.

### 9.1 Health Probes (`main.py`) — 2
| Method | Path | Purpose | Auth / Role | Key Codes |
|---|---|---|---|---|
| `GET` | `/health` | Liveness probe | Public | 200 |
| `GET` | `/ready` | DB connectivity readiness probe | Public | 200, 503 |

### 9.2 Authentication (`/api/v1/auth`) — 10
| Method | Path | Purpose | Auth / Role | Request / Response | Key Codes |
|---|---|---|---|---|---|
| `POST` | `/api/v1/auth/signup` | Register via GoTrue | Public (`RL: auth`) | `SignUpRequest` → GoTrue payload | 201, 400, 422, 429, 503 |
| `POST` | `/api/v1/auth/login` | Email/password login | Public (`RL: auth`) | `LoginRequest` → session payload | 200, 401, 422, 429, 503 |
| `POST` | `/api/v1/auth/refresh` | Refresh access token | Public (`RL: auth`) | `RefreshRequest` → session payload | 200, 401, 422, 429, 503 |
| `POST` | `/api/v1/auth/recover` | Trigger recovery email | Public (`RL: auth`) | `RecoverPasswordRequest` → GoTrue payload | 200, 400, 422, 429, 503 |
| `POST` | `/api/v1/auth/reset-password` | Complete recovery reset | Recovery Bearer (`RL: auth`) | `ResetPasswordRequest` → `{status}` | 200, 400, 401, 422, 429, 503 |
| `POST` | `/api/v1/auth/logout` | Best-effort GoTrue sign-out | Bearer JWT | `{status, user_id}` | 200, 401, 403, 503 |
| `GET` | `/api/v1/auth/google-url` | Origin-validated Google OAuth URL | Public (`RL: auth`) | `?redirect_to=` → `{url}` | 200, 400, 422, 429, 503 |
| `GET` | `/api/v1/auth/mode` | Auth mode & OAuth readiness | Public | `{mode, dev_auth_enabled, google_oauth_ready}` | 200 |
| `POST` | `/api/v1/auth/dev-login` | Isolated local RS256 dev login | Public (`PALATE_ENV=local` only) | `DevLoginRequest` → dev tokens | 200, 404, 422 |
| `GET` | `/api/v1/auth/me` | Current user profile | Bearer JWT | `UserProfileResponse` | 200, 401, 403, 404, 503 |

### 9.3 Audio Transcription (`/api/v1/audio`) — 1
| Method | Path | Purpose | Auth / Role | Request / Response | Key Codes |
|---|---|---|---|---|---|
| `POST` | `/api/v1/audio/transcribe` | In-memory Groq Whisper STT (`<=5 MB`) | Bearer JWT + `>=1` membership (`RL: 30/min/user`) | Multipart `file`, `language?` → `TranscriptionResponse` | 200, 400, 401, 403, 413, 422, 429, 503 |

### 9.4 Restaurants, Assets, Analytics & Memberships (`/api/v1/restaurants`) — 10
| Method | Path | Purpose | Auth / Role | Key Codes |
|---|---|---|---|---|
| `POST` | `/api/v1/restaurants` | Create restaurant (creator=`owner`) | Bearer JWT | 201, 401, 403, 409, 422 |
| `GET` | `/api/v1/restaurants` | List member restaurants | Bearer JWT | 200, 401, 403 |
| `GET` | `/api/v1/restaurants/{restaurant_id}` | Get restaurant details | `staff+` | 200, 401, 403, 404 |
| `PATCH` | `/api/v1/restaurants/{restaurant_id}` | Update profile/branding/status | `owner` | 200, 401, 403, 404, 422 |
| `POST` | `/api/v1/restaurants/{restaurant_id}/assets/{asset_type}` | Upload `logo` or `cover` image | `manager+` | 200, 400, 401, 403, 404, 422, 503 |
| `DELETE` | `/api/v1/restaurants/{restaurant_id}/assets/{asset_type}` | Delete `logo` or `cover` | `manager+` | 200, 401, 403, 404, 422, 503 |
| `GET` | `/api/v1/restaurants/{restaurant_id}/analytics/summary` | QR visits/views/sessions/tables (`?days=1..90`) | `staff+` | 200, 401, 403, 422 |
| `GET` | `/api/v1/restaurants/{restaurant_id}/memberships` | List restaurant members | `manager+` | 200, 401, 403 |
| `PATCH` | `/api/v1/restaurants/{restaurant_id}/memberships/{membership_id}` | Update member role (last-owner guard) | `owner` | 200, 400, 401, 403, 404, 422 |
| `DELETE` | `/api/v1/restaurants/{restaurant_id}/memberships/{membership_id}` | Remove member (last-owner guard) | `owner` | 204, 400, 401, 403, 404, 422 |

### 9.5 AI Menu Studio (`/api/v1/restaurants/{restaurant_id}/studio`) — 8
*(All `manager+`, isolated to `user_id`.)*
| Method | Path | Purpose | Key Codes |
|---|---|---|---|
| `GET` | `.../studio/sessions` | List active user Studio sessions | 200, 401, 403 |
| `POST` | `.../studio/sessions` | Create Studio session | 201, 401, 403, 404, 422 |
| `GET` | `.../studio/sessions/{session_id}` | Fetch single Studio session | 200, 401, 403, 404 |
| `DELETE` | `.../studio/sessions/{session_id}` | Archive session & clear proposal | 204, 401, 403, 404 |
| `POST` | `.../studio/sessions/{session_id}/messages` | Plan instruction → dry-run diff proposal (`RL: studio 20/min`) | 200, 401, 403, 404, 422, 429, 503 |
| `POST` | `.../studio/sessions/{session_id}/proposals/{proposal_id}/apply` | Apply proposal to draft (`409` on stale rev) | 200, 400, 401, 403, 404, 409 |
| `POST` | `.../studio/sessions/{session_id}/proposals/{proposal_id}/reject` | Reject proposal (draft unchanged) | 200, 401, 403, 404 |
| `POST` | `.../studio/sessions/{session_id}/ingest` | Attach & process menu files (`RL: ingest 10/min`) | 200, 400, 401, 403, 404, 422, 429, 503 |

### 9.6 Tables (`/api/v1/restaurants/{restaurant_id}/tables`) — 7
| Method | Path | Purpose | Role | Key Codes |
|---|---|---|---|---|
| `GET` | `.../tables` | Filter/list tables (`search`, `section`, `status`, `include_archived`) | `staff+` | 200, 401, 403 |
| `POST` | `.../tables` | Create single table (`tbl_<10 hex>`) | `manager+` | 201, 401, 403, 409, 422 |
| `POST` | `.../tables/bulk` | Bulk create up to 200 tables | `manager+` | 201, 401, 403, 409, 422 |
| `PATCH` | `.../tables/{table_id}` | Update table (QR code unchanged) | `manager+` | 200, 401, 403, 404, 409, 422 |
| `POST` | `.../tables/{table_id}/archive` | Soft-archive (preserves analytics) | `manager+` | 200, 401, 403, 404 |
| `POST` | `.../tables/{table_id}/restore` | Restore archived table | `manager+` | 200, 401, 403, 404, 409 |
| `POST` | `.../tables/bulk-action` | Bulk `activate`/`deactivate`/`archive`/`set_section` | `manager+` | 200, 401, 403, 404, 409, 422 |

### 9.7 QR Codes (`/api/v1/restaurants/{restaurant_id}/qr`) — 4
| Method | Path | Purpose | Role | Key Codes |
|---|---|---|---|---|
| `GET` | `.../qr/general` | Download general QR (`png`/`svg`/`pdf`) | `staff+` | 200, 400, 401, 403, 404 |
| `GET` | `.../qr/tables/{table_id}` | Download table QR (`png`/`svg`/`pdf`) | `staff+` | 200, 400, 401, 403, 404 |
| `POST` | `.../qr/export-zip` | Bulk QR ZIP export (`RL: qr 20/min`) | `staff+` | 200, 400, 401, 403, 404, 429 |
| `POST` | `.../qr/printable-pdf` | A4 2×2 printable PDF table cards (`RL: qr 20/min`) | `staff+` | 200, 400, 401, 403, 404, 429 |

### 9.8 Menus, Revisions & Embeddings (`/api/v1/restaurants/{restaurant_id}/menus`) — 14
| Method | Path | Purpose | Role | Key Codes |
|---|---|---|---|---|
| `POST` | `.../menus` | Create menu | `manager+` | 201, 401, 403, 409, 422 |
| `GET` | `.../menus` | List menus | `staff+` | 200, 401, 403 |
| `GET` | `.../menus/{menu_id}/draft` | Current draft snapshot | `staff+` | 200, 401, 403, 404 |
| `GET` | `.../menus/{menu_id}/published` | Current published snapshot | `staff+` | 200, 401, 403, 404 |
| `GET` | `.../menus/{menu_id}/revisions` | Paginated revision summaries | `staff+` | 200, 401, 403, 404 |
| `GET` | `.../menus/{menu_id}/revisions/{revision_id}` | Full revision detail & snapshot | `staff+` | 200, 401, 403, 404 |
| `POST` | `.../menus/{menu_id}/operations` | Apply 11 typed manual ops | `staff` (`ChangeAvailabilityOp` only) / `manager+` (all) | 200, 400, 401, 403, 404, 409, 422 |
| `POST` | `.../menus/{menu_id}/revisions/{revision_id}/review` | Review & approve revision | `manager+` | 200, 400, 401, 403, 404 |
| `POST` | `.../menus/{menu_id}/revisions/{revision_id}/publish` | Publish reviewed revision + enqueue embedding sync | `manager+` | 200, 400, 401, 403, 404 |
| `POST` | `.../menus/{menu_id}/rollback` | Non-destructive rollback + optional publish | `manager+` | 200, 400, 401, 403, 404 |
| `POST` | `.../menus/{menu_id}/availability/publish` | Scoped live availability publish | `staff+` | 200, 400, 401, 403, 404 |
| `GET` | `.../menus/{menu_id}/audit-logs` | Latest audit entries (`limit` 1..100) | `staff+` | 200, 401, 403 |
| `GET` | `.../menus/{menu_id}/embedding-status` | Embedding coverage & job status | `staff+` | 200, 401, 403 |
| `POST` | `.../menus/{menu_id}/embedding-sync` | Manually enqueue embedding sync | `manager+` | 200, 401, 403, 404 |

### 9.9 Ingestion Jobs (`.../menus/{menu_id}/ingestion-jobs`) — 5
| Method | Path | Purpose | Role | Key Codes |
|---|---|---|---|---|
| `POST` | `.../ingestion-jobs` | Upload 1..20 files (`Idempotency-Key`, `RL: ingest 10/min`) | `manager+` | 202, 400, 401, 403, 404, 422, 429, 503 |
| `GET` | `.../ingestion-jobs` | List latest 50 ingestion jobs | `staff+` | 200, 401, 403 |
| `GET` | `.../ingestion-jobs/{job_id}` | Poll job status | `staff+` | 200, 401, 403, 404 |
| `POST` | `.../ingestion-jobs/{job_id}/resume` | Submit spreadsheet column mappings & re-queue | `manager+` | 200, 401, 403, 404, 409 |
| `POST` | `.../ingestion-jobs/{job_id}/cancel` | Cancel active/queued job | `manager+` | 200, 401, 403, 404, 409 |

### 9.10 Change Sets (`.../menus/{menu_id}/change-sets`) — 8
| Method | Path | Purpose | Role | Key Codes |
|---|---|---|---|---|
| `GET` | `.../change-sets` | List latest 50 change sets | `staff+` | 200, 401, 403 |
| `GET` | `.../change-sets/{change_set_id}` | Get change set detail | `staff+` | 200, 401, 403, 404 |
| `GET` | `.../change-sets/{change_set_id}/preview` | Dry-run change application preview | `manager+` | 200, 401, 403, 404 |
| `POST` | `.../change-sets/{change_set_id}/approve-all` | Bulk-approve non-conflicting changes | `manager+` | 200, 401, 403, 404, 409 |
| `POST` | `.../change-sets/{change_set_id}/changes/{change_id}/approve` | Approve one change | `manager+` | 200, 400, 401, 403, 404, 409 |
| `POST` | `.../change-sets/{change_set_id}/changes/{change_id}/reject` | Reject one change | `manager+` | 200, 401, 403, 404, 409 |
| `POST` | `.../change-sets/{change_set_id}/changes/{change_id}/resolve` | Resolve conflict/ambiguous match | `manager+` | 200, 400, 401, 403, 404, 409 |
| `POST` | `.../change-sets/{change_set_id}/apply` | Atomically apply approved changes to new draft | `manager+` | 200, 400, 401, 403, 404, 409 |

### 9.11 Public Customer Menu, Assets, Tables & Events (`/api/v1/public/restaurants`) — 6
| Method | Path | Purpose | Auth | Key Codes |
|---|---|---|---|---|
| `GET` | `.../public/restaurants/{slug}` | Active restaurant profile & safe branding | Public | 200, 404 |
| `GET` | `.../public/restaurants/{slug}/menu` | Published menu (`?menu_id=`, non-archived only) | Public | 200, 404, 422 |
| `GET` | `.../public/restaurants/{slug}/menu/items` | Filtered item search (`q`, `dietary_type`, `category`, pagination) | Public | 200, 404, 422 |
| `GET` | `.../public/restaurants/{slug}/assets/{asset_type}` | Public `logo`/`cover` (`CSP: sandbox`, 1h cache) | Public | 200, 404, 422, 503 |
| `GET` | `.../public/restaurants/{slug}/tables/{public_code}` | Resolve QR table code (`active`/`inactive`/`archived`/`invalid`) | Public | 200, 404 |
| `POST` | `.../public/restaurants/{slug}/events` | Deduplicated anonymous `qr_landing`/`menu_view` (`RL: 30/min`) | Public | 201, 400, 404, 422, 429 |

### 9.12 Public Conversational AI (`/api/v1/public/restaurants`) — 9
*(All enforce `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, dual IP+token `RL: chat 30/min`. Path-token variants return `404` in `PALATE_ENV=production`.)*
| Method | Path | Purpose | Auth | Key Codes |
|---|---|---|---|---|
| `POST` | `.../{slug}/conversations` | Create 24h anonymous session | Public | 201, 404, 422, 429 |
| `GET` | `.../{slug}/conversations/session` | Fetch session | `X-Palate-Session-Token` header | 200, 401, 404, 410, 429 |
| `POST` | `.../{slug}/conversations/messages` | Send Ask Palate turn (JSON) | `X-Palate-Session-Token` header | 200, 401, 404, 410, 422, 429, 503 |
| `POST` | `.../{slug}/conversations/messages/stream` | Send Ask Palate turn (validated SSE) | `X-Palate-Session-Token` header | 200, 401, 404, 410, 422, 429, 503 |
| `DELETE` | `.../{slug}/conversations/session` | Reset or end (`?end=true`) session | `X-Palate-Session-Token` header | 200, 401, 404, 410, 429 |
| `GET` | `.../{slug}/conversations/{session_token}` | Legacy fetch session (blocked in prod) | Path token | 200, 404, 410, 429 |
| `POST` | `.../{slug}/conversations/{session_token}/messages` | Legacy JSON turn (blocked in prod) | Path token | 200, 404, 410, 422, 429, 503 |
| `POST` | `.../{slug}/conversations/{session_token}/messages/stream` | Legacy SSE turn (blocked in prod) | Path token | 200, 404, 410, 422, 429, 503 |
| `DELETE` | `.../{slug}/conversations/{session_token}` | Legacy reset/end (blocked in prod) | Path token | 200, 404, 410, 429 |

---

## 10. Security and Privacy

- **JWT & JWKS:** Supabase `RS256`/`ES256` JWKS verification (300s cache, strict `exp`/`sub`/`aud`/`iss` claims). Local RS256 dev auth disabled outside `PALATE_ENV=local` (`404`).
- **RBAC & Tenant Isolation:** `staff < manager < owner` + `app.current_restaurant_id` session GUC + composite tenant FKs (`0007`) + Studio per-user scoping.
- **PostgreSQL RLS:** Enabled (deny-all for PostgREST) across all 16 application tables (`0007` + `configure_supabase_rls.py`).
- **Private Object Storage:** Keys scoped to `restaurants/{restaurant_id}/{uuid}_{safe_name}` with traversal guards, 64 KiB streaming read limits, extension/MIME allowlists, magic bytes, and Pillow verification.
- **Edge & API Hardening:** `staging-gateway.mjs` proxy token (`hmac.compare_digest`), cookie stripping, strict CORS allowlist, origin validation on OAuth & QR `base_url`, HSTS in production, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` + `Cache-Control: no-store` on conversations, server-generated request IDs, and sanitized `ErrorResponse`.
- **Rate Limiting:** Thread-safe 60s sliding-window LRU (`max_keys=10000`) returning `429` + `Retry-After` (auth `20/min`, ingest `10/min`, studio `20/min`, qr `20/min`, chat/events/STT `30/min`).
- **Idempotency:** `Idempotency-Key` header on ingestion jobs (menu-scoped in `0007`), `menu_change_sets` unique key, and `conversation_requests` replay table with reset tombstones.
- **AI Safety & Privacy:** 4-regex prompt-injection precheck, no disk caching on customer turns (`4b_intent`/`4b_waiter_*`), validated-only SSE, zero-retention in-memory audio transcription, access-log token redaction, and `hide_parameters=True` in SQLAlchemy.
- **Secret Management:** All secrets loaded solely from environment variables / platform secret stores; `.env` excluded from Git; `Settings._validate_supabase_project_identity` prevents cross-project misconfiguration.

---

## 11. Deployment Architecture

See [SYSTEM_ARCHITECTURE.md Section 5](architecture/SYSTEM_ARCHITECTURE.md#5-deployment-runtime-environments--cicd) for the full topology, preflight checks, CI/CD jobs, and environment variable catalog.

- **Staging Stack (Verified Live):** Cloudflare Workers Free (`palate-staging.nayaklabs-ai.workers.dev`) + Render Free (`palate-staging-api-sukk.onrender.com`, `start_staging.py`) + Supabase Free (`sshcnvnhtcmxeyxuwnru`, `ap-south-1`).
- **Worker Operating Model:** Because Render Free has no background worker tier, ingestion jobs run via an operator-hosted `python -m backend.app.workers.ingestion_worker` during test windows; embedding sync uses FastAPI `BackgroundTasks` (up to 300 items) + lazy recovery on Ask Palate + worker loop polling.
- **Production Readiness:** **No production environment exists yet.** Staging requires migration `0007` approval, `GEMINI_API_KEY` on Render, custom SMTP, `prod-ca-2021.crt` (`verify-full`), always-on backend/worker compute, and distributed rate limiting before public production launch.

---

## 12. Non-Functional Requirements

Measured values strictly distinguish **Staging**, **Live Provider**, and **Local/Simulated/Cached** runs:

| Dimension | Category / Evidence | Measured / Observed Value | Target / Requirement |
|---|---|---|---|
| **API Warm Latency** | Live Staging (`PHASE6_2_ACCEPTANCE_REPORT.md`) | `/health` `0.46s`, `/ready` `1.22s`, `/auth/mode` `0.30–0.91s`, deterministic Ask Palate `3.85–4.19s` | `<500 ms` deterministic |
| **Cold Start** | Live Staging (Render Free >15m idle) | **`>30s`–`>35s`** wakeup timeout | `<2s` (requires always-on paid tier) |
| **Workers Bundle** | Live Staging (`3f2fc27`) | `6,133.41 KiB` uncompressed / `1,279.01 KiB` gzipped (`127 ms` startup) | `<=65,536 KiB` uncompressed CI gate |
| **AI Token Efficiency** | Live Provider Phase 4A.1 (`n=16`, 273 items) | `adaptive_hybrid`: `26,133` tokens (**93.7% lower** than full-context `413,594`), `1.000` recall, `0` final violations | `>=85%` reduction, `0` violations |
| **Live Chat Latency** | Live Provider Phase 5C (273 items, Gemini Flash) | **`2.62s–24.90s`** uncached (intermittent `503`) | `<3s` median / `<6s` P95 (*not yet met*) |
| **Publish & R3 Provider Latency** | Live Provider Local (`DEVELOPMENT_LOG.md`) | Publish `15.19 ms`, Gemini embed (3 items) `736.89 ms`, Groq Studio `575.36 ms`, Whisper EN/HI `439/323 ms` | Publish `<500 ms` (*met*) |
| **Local Fastpath Routing** | **Local Harness Only** (`PHASE5D`, 0 DB/network/LLM) | `0.92–2.15 ms` median (`0` LLM calls) | Informational only (not live SLA) |
| **PWA Mobile Load** | Local Chromium `390×844` (273 items) | Load `193 ms` (Phase 3) / `469 ms` (Phase 5C), `722–755 KB` JS, zero Carbon CSS | Fast 4G mobile load |
| **Reliability & Offline** | Local Playwright & Worker tests | SW offline reload verified; lease recovery `120s` (ingest) / `90s` (embed) | Zero data loss on crash/refresh |
| **Accessibility & Responsiveness** | Iteration 2 Redesign Telemetry | `28/28` overflow checks OK (`1440/1280/768/390`), WCAG `3.0:1` QR guard, reduced-motion/transparency media queries | Zero horizontal overflow, readable contrast |
| **Cost Constraints** | Free-Tier Design | `$0/mo` staging (Workers Free, Render Free, Supabase Free, Gemini/Groq free tiers) | Zero unapproved paid infra |

---

## 13. Testing and Acceptance Criteria

### Exact Verification Results Executed on 2026-12-24 (Current Branch `d092810` + Redesign)

| Suite / Check | Exact Command | Result | Duration / Notes |
|---|---|---|---|
| **Backend Full Suite** (22 local test files: unit, PG integration, auth/RBAC, ingestion, revisions/publish, conversations, RAG, embeddings, Studio, voice STT, concurrency, Step 2 stabilization) | `E:\palate\.venv\Scripts\pytest.exe -v` | **PASS — 105 passed, 0 failed, 4 skipped** (10 warnings) | `74.85s` against local Docker PG 17 (`127.0.0.1:5433`) |
| **Hosted Cloud Suite** (`test_supabase_live.py`) | `RUN_CLOUD_TESTS=1 pytest -v tests/test_supabase_live.py` | **BLOCKED / SKIPPED (4 tests)** | Requires `RUN_CLOUD_TESTS=1` opt-in & hosted Supabase approval (no hosted mutations permitted in this audit) |
| **Frontend Clean Install** | `cd frontend && npm ci` | **PASS** | Added 922 packages cleanly |
| **Strict TypeScript** | `cd frontend && npx tsc --noEmit` | **PASS** | 0 errors |
| **ESLint** | `cd frontend && npm run lint` | **PASS** | 0 errors, 0 warnings |
| **Production Build & Serwist SW** | `cd frontend && npm run build` | **PASS** | 20 routes + `/sw.js` |
| **Cloudflare Staging Gateway** | `node --test frontend/staging-gateway.test.mjs` | **PASS — 2/2 passed** | `166.17 ms` |
| **Playwright E2E Suite** (7 specs) | `cd frontend && npx playwright test` | **PASS — 7/7 passed** | `1.3m` against local API + worker + Next.js (`ai-menu-studio`, `ask-palate-ui`, `auth-and-onboarding`, `customer-pwa`, `ingestion-and-review`, `menu-editor-and-publish`, `workspace-tables-qr`) |
| **Live Gemini / Groq Quota & 105-Scenario Benchmark** | `make ai-eval-all` / `make ai-e2e-eval` | **BLOCKED** | Requires live external LLM quotas & operator approval; historical Phase 4A/5C/R3 numbers recorded in Section 12 |
| **Physical iOS Safari / Android Chrome PWA & Mic Test** | Manual device test | **BLOCKED** | No physical mobile devices attached in automated run |

### Core Acceptance Criteria
1. All local pytest suites (`105/105` non-cloud) and Playwright specs (`7/7`) pass with `0` failures and `0` safety violations.
2. OpenAPI (`frontend/openapi.json`) and generated TS client (`api-types.ts`) stay 1:1 synced (`84/84` operations).
3. Zero secrets committed or emitted in logs, error payloads, or documentation.
4. No customer-facing endpoint ever exposes drafts, archived items, raw LLM tokens, or unvalidated allergen guarantees.

---

## 14. Limitations and Roadmap

### 14.1 Implemented (Current Codebase)
- Full multi-tenant restaurant portal (`/dashboard/*`, 12 pages) with RBAC (`owner`/`manager`/`staff`) and Iteration 2 charcoal/black visual redesign (local branch).
- Universal multimodal menu ingestion (Image, PDF, CSV, Excel, JSON, manual ops) with persistent item IDs, duplicate detection, change-set review, and PostgreSQL async worker.
- Immutable menu revisions, optimistic concurrency, scoped live availability publish, and non-destructive rollback.
- Permanent table QR codes (`tbl_<10 hex>`), WCAG contrast guard, PNG/SVG/ZIP/A4 PDF export, and privacy-conscious QR engagement analytics.
- AI Menu Studio with 10 operation intents, dry-run diff previews, file attach, and Groq Whisper voice dictation (`en`/`hi`/`kn`/`auto`).
- Offline-capable Customer Mobile PWA (`/m/[slug]`) with search/filters, modifiers/combos, deterministic shortlist reconciliation, dark mode, and Ask Palate adaptive hybrid RAG with 3072-dim dish embeddings and validated-only SSE.

### 14.2 Outstanding Improvements & Active Blockers
- **Git & Release Alignment:** Reconcile and approve local `step2/platform-stabilization` (`d092810`), `feature/palate-dashboard-visual-redesign`, and upstream `origin/main` (`67717d5`, `3a0798b`). Note `studio.py:104` `app.state.intelligence_provider` sharing caveat once `67717d5` is merged.
- **Cloud Migration & Staging Config:** Apply migration `0007_step2_stabilization` to Supabase after backup & approval; set `GEMINI_API_KEY` on Render staging; mount `prod-ca-2021.crt` for `sslmode=verify-full`; configure custom SMTP (beyond 2 emails/hr).
- **Runtime Reliability:** Render Free `>30s` cold starts, no always-on hosted worker (jobs queue until operator runs CLI worker), single-instance in-memory rate limiter, synchronous `process_job` inside Studio `/ingest`, and `public.py:310` reading `request.client.host` directly instead of `get_client_ip(request)`.
- **Security & Scale Debt:** Add permissive Postgres RLS policies + non-owner `NOBYPASSRLS` runtime role, JWT revocation/blocklist on logout, signed CDN URLs for public assets, and migrate JSONB vectors to `pgvector` when menu scale grows.
- **UX & Coverage Gaps:** Standalone category CRUD, Studio `EditAddOnsOp`/`EditCombosOp`/`none_declared`, `/dashboard/import` Cancel button, E2E specs for `/dashboard/review`, `/dashboard/settings`, `/reset-password`, and unmocked Studio/Ask Palate staging smoke tests; physical iOS Safari & Android Chrome PWA + mic checks; complete 105-scenario Phase 5C benchmark.
- **Deprecation Warnings Observed in Tests:** `fitz` → `import pymupdf`, Alembic `path_separator` config, Starlette `HTTP_422_UNPROCESSABLE_ENTITY` → `HTTP_422_UNPROCESSABLE_CONTENT` in `routers/qr.py:158`.

### 14.3 Future Roadmap (Not Yet Implemented)
1. **Core Polish & Worker Automation (R4):** Hosted cron/always-on worker, Groq↔Gemini automatic failover, real-time conversational voice in Ask Palate, AI dish descriptions/translations, and SQL-aggregated analytics.
2. **Multi-Outlet & Team Management:** Organizations/brands/outlets, staff email invitations, granular roles (`waiter`, `chef`, `cashier`), centralized catalog with outlet overrides.
3. **Ordering & Kitchen Operations:** Server cart, QR table/group ordering, order lifecycle state machine, realtime updates, `/dashboard/orders`, Kitchen Display System (`/dashboard/kds`).
4. **Payments & Billing:** Payment gateway integration (Razorpay/Stripe/UPI/cash), refunds, immutable transactions ledger, customer invoices.
5. **CRM, Loyalty & Inventory:** Customer profiles, feedback/reviews, coupons/loyalty, ingredients, BOM recipes, automatic stock deduction, food-cost analytics.
6. **Notifications & Platform SaaS:** In-app/email/WhatsApp/SMS `notification_outbox`, subscriptions, trials, GST invoices, entitlements, AI credits, custom domains, and production DR. *(Deferred until core product completion.)*
