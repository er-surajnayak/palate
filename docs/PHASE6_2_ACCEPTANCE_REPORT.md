# Palate — Phase 6.2 Hosted Data Integration & Live Product Acceptance Report

**Date:** 2026-12-14  
**Reviewed Baseline Commit:** `da0c1e091bd8f91a5e6d7faaef643ff7ffd04442`  
**Infrastructure Cost Target:** ₹0/month (Cloudflare Workers Free, Render Free, Supabase Free)

## 1. Hosted URLs & Staging Tenant

- **Frontend (Cloudflare Workers Free):** `https://palate-staging.nayaklabs-ai.workers.dev` (historical note: Basic Auth tester gate was active during the 2026-12-14 test run and subsequently removed on 2026-12-17 in commit `19c2fc2`).
- **Backend (Render Free):** `https://palate-staging-api.onrender.com` during the 2026-12-14 run; recovered on 2026-12-18 to service `srv-dci2rp2fngtc73fo05jg` at `https://palate-staging-api-sukk.onrender.com` (direct unauthenticated requests without `X-Palate-Staging-Proxy-Token` return `403`).
- **Database & Storage:** Existing Supabase project `Palate` (`sshcnvnhtcmxeyxuwnru`, PostgreSQL 17.12, Alembic head `0004_phase5a_requests`, private bucket `menu-uploads` with `public=False`).
- **Staging Restaurant:** `Palate Staging Bistro` (`slug: staging-bistro`, `id: b81d3210-7997-49c1-99a0-b3fd30c24e53`, currency `INR`, timezone `Asia/Kolkata`).
- **Staging Owner Account:** `palate-staging-owner@example.com` (`id: 686ced91-22d2-4569-b6c9-88435c9fc39e`, role `owner`, confirmed in Supabase Auth).
- **Customer Menu URL:** `https://palate-staging.nayaklabs-ai.workers.dev/m/staging-bistro`
- **Table QR URL:** `https://palate-staging.nayaklabs-ai.workers.dev/m/staging-bistro?table=T1`

![Staging Bistro Table T1 QR Code](assets/phase6_2/staging-bistro-qr.png)

---

## 2. Actual Test Results

### Task 1 — Hosted Restaurant Onboarding & Auth
- `GET /api/v1/auth/mode` → `200` (`{"mode":"live","dev_auth_enabled":false,"google_oauth_ready":true}`).
- `POST /api/v1/auth/dev-login` → `404` (disabled in production).
- `GET /api/v1/auth/google-url?redirect_to=https://palate-staging.nayaklabs-ai.workers.dev/login` → `200`, pointing to `https://sshcnvnhtcmxeyxuwnru.supabase.co/auth/v1/authorize`.
- `POST /api/v1/auth/signup` hit Supabase's free-tier email rate limit (`429 over_email_send_rate_limit`); staging owner `palate-staging-owner@example.com` was provisioned as email-confirmed via Supabase Admin API, and live `POST /api/v1/auth/login` → `200`, `GET /api/v1/auth/me` → `200`, and `POST /api/v1/restaurants` → `201` succeeded end-to-end through Cloudflare → Render → Supabase.
- `GET /api/v1/restaurants` without JWT → `401`.

### Task 2 — Hosted Ingestion, Review, Edit & Publication
- Operator-run `backend.app.workers.ingestion_worker` connected to hosted `HOSTED_DATABASE_URL` and Supabase Storage `menu-uploads` with `GEMINI_API_KEY=""`.
- Owner logged in at `/login`, created `Main Menu` in `/dashboard`, uploaded `frontend/tests/fixtures/synthetic_menu.json` in `/dashboard/import`, and the local worker (`worker-8d33d15e`) claimed the queued job, downloaded the file from private bucket `menu-uploads` (`HTTP 200`), and marked the job `completed`.
- Owner reviewed extracted items (`Peach Iced Tea`, `Garden Burger`, `Bistro Lunch Combo`) in `/dashboard/menu`, published Revision #1 in `/dashboard/revisions`, and generated the stable QR URL in `/dashboard/qr`.
- Unauthenticated access to Supabase Storage `menu-uploads` (both `/object/public/...` and `/object/...`) returned `400` (private bucket enforced).

### Task 3 — Customer Experience (iPhone 15 Viewport `390 × 844`)
- **Menu & Table QR Route (`/m/staging-bistro?table=T1`):** Rendered `Table T1` badge, `Beverages` (`Peach Iced Tea`, ₹90) and `Mains` (`Garden Burger` ₹160, `Bistro Lunch Combo` ₹220).
- **Search & Dietary Filters:** Search `"Peach"` filtered to `Peach Iced Tea` and hid `Garden Burger`; `Vegan` filter showed `Peach Iced Tea` and hid `Garden Burger`.
- **Budget Filter:** `≤ ₹150` showed `Peach Iced Tea` (₹90) and hid `Garden Burger` (₹160).
- **Dish Details, Variants & Add-ons:** Selected `Peach Iced Tea` → `Large` (₹130) + `Fresh Mint` (+₹15) → calculated `₹145` and added to shortlist.
- **Shortlist & Session Restoration:** Shortlist displayed `Peach Iced Tea (Large · Fresh Mint)` with Estimated Meal Total `₹145`; page reload preserved `Table T1` and `Shortlist (1)`.
- **Availability Updates After Publication:** `POST /api/v1/restaurants/{id}/menus/{menu_id}/availability/publish` with `unavailable` returned `200` and updated `/api/v1/public/restaurants/staging-bistro/menu` immediately (`availability: unavailable`), then restored to `available`.
- **Light & Dark Themes:** Theme toggle switched `html.class` to `dark` (`rgb(20, 18, 16)`) and back cleanly.
- **Service Worker & Offline Behavior:** `/sw.js` registered and active (`scope: https://palate-staging.nayaklabs-ai.workers.dev/`). `palate-public-pages-v1` cached `/m/staging-bistro` and `palate-public-menus-v1` cached `/api/v1/public/restaurants/staging-bistro/menu`. With `context.setOffline(true)`, reloading `/m/staging-bistro` rendered `Peach Iced Tea`. After visiting `/dashboard` and running `/conversations` requests, **zero** `/dashboard`, `/api/v1/restaurants`, `/api/v1/auth`, or `/conversations` paths were present in any Cache Storage bucket.

### Task 4 — AI Integration Baseline (Hosted Menu)
| Check | Endpoint / Query | HTTP | Latency | Strategy / Calls | Result |
| --- | --- | --- | --- | --- | --- |
| Create session | `POST /conversations` (`table_number: T1`) | `201` | `2.43s` | — | `cache-control: private, no-store`, `pragma: no-cache` |
| Missing header | `POST /conversations/messages` (no `X-Palate-Session-Token`) | `401` | — | — | Rejected (`Missing X-Palate-Session-Token header.`) |
| Budget query | `"Show dishes under ₹100."` | `200` | `3.95s` | `direct_budget`, `llm_attempts=0`, `embedding_calls=0` | Returned `1x Peach Iced Tea (₹90)` |
| Compare query | `"Compare Peach Iced Tea and Garden Burger."` | `200` | `3.99s` | `direct_compare`, `llm_attempts=0`, `embedding_calls=0` | Returned `Peach Iced Tea (₹90)` vs `Garden Burger (₹160)` |
| Availability query | `"Is Garden Burger available?"` | `200` | `4.19s` | `clarification` | Returned structured clarification response |
| SSE stream | `POST /conversations/messages/stream` (`"Show dishes under ₹100."`) | `200` | `3.85s` | `direct_budget`, `llm_attempts=0` | `text/event-stream; charset=utf-8`, `cache-control: private, no-store`, events: `status`, `validated_response`, `done` |
| Idempotency | Duplicate `client_request_id` | `200` / `200` | — | — | Identical JSON response bodies |
| Single-dish price | `"What is the price of Peach Iced Tea?"` | `503` | `3.10s` | Provider unset | Fell through to LLM provider (`GEMINI_API_KEY` unset) → graceful `503` |
| Open-ended query | `"Recommend a surprise chef special..."` | `503` | `2.77s` | Provider unset | Graceful `503` (`The dining assistant is temporarily unavailable. Retry shortly or browse the menu directly.`) |

### Task 5 — Deployment Security & TLS Investigation
- **Why `sslmode=verify-full` was replaced in `88b7d9e`:** `aws-1-ap-south-1.pooler.supabase.com:5432` presents a leaf certificate (`*.pooler.supabase.com`) signed by `Supabase Intermediate 2021 CA` (chaining to `Supabase Root 2021 CA`, distributed as `prod-ca-2021.crt`), which is not in the OS/certifi WebPKI trust store. Both `sslmode=verify-full` (default `~/.postgresql/root.crt` missing) and `sslmode=verify-full&sslrootcert=system` / `certifi` fail with `certificate verify failed`.
- **Fix applied:** `scripts/start_staging.py` now enforces `sslmode=verify-full` whenever `sslrootcert` (in `DATABASE_URL` or `PGSSLROOTCERT`) is configured, while retaining `sslmode in {"require", "verify-ca", "verify-full"}` when no custom root CA is mounted yet.
- **Security checks:**
  - Direct Render backend without `X-Palate-Staging-Proxy-Token` → `403`
  - Cloudflare Workers anonymous `/` → `401`
  - Cloudflare Workers anonymous `/api/v1/...` → `403`
  - Cloudflare Workers cross-origin `POST` (`Origin: https://evil.example`) → `403`
  - Private `/api/v1/restaurants` without JWT → `401`

---

## 3. Journey Screenshots

| Owner Dashboard | Ingestion Completed | Menu Editor |
| --- | --- | --- |
| ![Owner Dashboard](assets/phase6_2/01-owner-dashboard.png) | ![Ingestion Completed](assets/phase6_2/02-owner-ingestion-completed.png) | ![Menu Editor](assets/phase6_2/03-owner-menu-review.png) |

| Owner QR Code | Customer Mobile (`390×844`) | Customer Shortlist |
| --- | --- | --- |
| ![Owner QR](assets/phase6_2/04-owner-qr.png) | ![Customer Mobile](assets/phase6_2/05-customer-mobile-menu.png) | ![Customer Shortlist](assets/phase6_2/06-customer-shortlist.png) |

| Dark Theme | Offline Menu (SW) | Ask Palate |
| --- | --- | --- |
| ![Dark Theme](assets/phase6_2/07-customer-dark-theme.png) | ![Offline Menu](assets/phase6_2/08-customer-offline.png) | ![Ask Palate](assets/phase6_2/09-customer-ask-palate.png) |

---

## 4. Cold & Warm API Latency

- **Render Cold Start (after >15 min idle):** `>30s` (initial 30s client timeout hit `ReadTimeout` while Render Free instance woke up).
- **Render Warm `/health`:** `0.46s` (`200`).
- **Render Warm `/ready`:** `1.22s` (`200`).
- **Cloudflare → Render `/api/v1/auth/mode` (warm):** `0.30s`–`0.91s` (`200`).
- **Deterministic AI `/conversations/messages` (warm):** `3.85s`–`4.19s` (`200`).

---

## 5. Known Defects, Blockers & Remaining Work

1. **Gemini Provider (`GEMINI_API_KEY` unset on Render):** Open-ended queries and single-dish price phrasing (`"What is the price of Peach Iced Tea?"`) fall through to the LLM provider and return graceful `503`. Enabling `GEMINI_API_KEY` after verifying Gemini HTTP 400 and data-use terms remains pending.
2. **Supabase `prod-ca-2021.crt` on Render:** Full `sslmode=verify-full` on Render requires downloading `prod-ca-2021.crt` from the Supabase Dashboard and setting `sslrootcert` + `sslmode=verify-full` in Render's `DATABASE_URL`.
3. **Supabase Free Email Rate Limit:** Public `/auth/v1/signup` is capped at 2 confirmation emails/hour on Supabase's default SMTP.
4. **Physical iPhone Safari PWA & Cafe Stories Dataset:** Physical iOS Safari testing and importing the 273-item Cafe Stories dataset remain gated on explicit approval.
5. **Resource Utilization:** Cloudflare Workers Free (`5,893.51 KiB` uncompressed / `1,240.36 KiB` gzipped), Render Free (1 web service, 512 MB RAM), Supabase Free (1 staging restaurant, 3 menu items, 2 synthetic upload objects), ₹0/month incremental spend.
