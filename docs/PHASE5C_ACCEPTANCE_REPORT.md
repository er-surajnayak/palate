# Palate — Phase 5C Final Acceptance Report

**Date:** 2026-12-10  
**Branch:** `main` (unified Antigravity single-agent workspace `/Users/surajnayak/palate`)  
**Baseline:** `1d6350a` + Phase 5C backend hardening, token-free header routes, and acceptance verification

---

## 1. Implemented Fixes & Workspace Consolidation

- **Single-Agent Consolidation:** Removed obsolete Codex parallel worktrees (`/Users/surajnayak/palate-phase4c-backend`, `/Users/surajnayak/palate-phase5a`) via `git worktree remove` (verified 0 unique commits vs `main`), and updated `AGENTS.md` to reflect Antigravity as sole implementation agent.
- **Monetary & Context Hardening (`backend/app/services/intelligence/context.py`):**
  - Rejected negative (`-₹200`, `budget -500`), zero (`₹0`), and excessive (`> 10M` major units) budgets with clarification prompts instead of parsing unsigned digits.
  - Added `"spending limit"` and `"forget"`/`"clear"` support in explicit removal cues (`apply_explicit_removals` and `normalize_explicit_inr_budget`).
- **Token-Free Header Routes & OpenAPI Sync (`backend/app/api/routers/conversations.py`, `backend/app/api/main.py`, `frontend/src/lib/customer/ask-palate-api.ts`):**
  - Added `X-Palate-Session-Token` header-based routes (`/conversations/session`, `/conversations/messages`, `/conversations/messages/stream`) and CORS `allow_headers` support so session tokens no longer travel in URL paths, while retaining legacy `/{session_token}` routes for backward compatibility.
  - Regenerated `frontend/openapi.json` and `frontend/src/lib/api-types.ts`, and migrated `ask-palate-api.ts` and Playwright mocks to the token-free routes.
- **Cache Inspection:** Verified `.cache/intelligence/` does not exist on disk (no stale private conversation cache files present).

## 2. Actual Test Results

| Suite | Command | Result |
| --- | --- | --- |
| Backend + PostgreSQL Integration | `make test-integration` | **79 passed, 4 skipped** (`test_supabase_live.py` skipped without `RUN_CLOUD_TESTS=1`) |
| Hosted Supabase Cloud Suite | `SSL_CERT_FILE=$(...) make cloud-test` | **4 passed** (`0004_phase5a_requests` + RLS on 13 tables, Auth/JWKS, Storage, E2E isolation) |
| Frontend ESLint | `cd frontend && npm run lint` | **0 errors** (1 pre-existing `<img>` warning in `dashboard/qr/page.tsx`) |
| Frontend Production Build + TypeScript | `cd frontend && npm run build` | **Passed** (TypeScript strict check + Serwist `/sw.js`) |
| Complete Playwright E2E Suite | `PLAYWRIGHT_BASE_URL=http://127.0.0.1:3000 npx playwright test` | **5 passed in 32.9s** (`ask-palate-ui`, `auth-and-onboarding`, `customer-pwa`, `ingestion-and-review`, `menu-editor-and-publish`) |

## 3. Database Migration Status

- `0004_phase5a_requests (head)` applied to local `palate_dev`, local `palate_test`, and hosted Mumbai Supabase (`sshcnvnhtcmxeyxuwnru`) via `make cloud-migrate`.
- Verified `conversation_requests` foreign key (`ON DELETE CASCADE`), `uq_conv_request_id`, and `RLS: True` across all 13 public tables.

## 4. AI Retrieval & Live 273-Item Cafe Stories Evaluation

- **Live Embedding Lifecycle (`gemini-embedding-001`, `dim=3072`):** Verified on `palate_test` (`initial_embedded: 2`, `after_price_avail_change: 0`, `after_desc_change: 1`). Full 273-item sync via `make ai-sync-embeddings` hit the Gemini free-tier `100 RPM` limit (`EmbedContentRequestsPerMinutePerUserPerProjectPerModel-FreeTier`).
- **105-Scenario Benchmark (`make ai-eval-resume` + `make ai-eval-report`):** `adaptive_hybrid` reached `20` scenarios (`19` valid, `1` error, `mean_retrieval_recall: 1.0`, `multi_turn_retention: 1.0`, `final_validated_violations: 0`, `successful_recommendation_rate: 0.80`).
- **Live Cafe Stories Evaluation (`.cache/phase5c_live_eval.json`, `cafe-stories-dev`, 273 items):**
  - **Continuous 6-Scenario Run:**
    1. `"Suggest affordable snacks under ₹100"` → `ok`, `Veg grill sandwich (₹70)`, `budget_minor=10000`, `0` violations (`24,901 ms` cold).
    2. `"We are 3 people, one is vegetarian"` → `ok`, `meal_combo=true`, `Veg grill sandwich (₹70)` + `Black Tea/Coffee (₹20)`, `group_size=3`, `0` violations (`8,129 ms`).
    3. `"Our total budget is ₹800"` → `ok`, `meal_combo=true`, 2 combos (`₹150`, `₹190`), `budget_minor=80000`, `0` violations (`8,622 ms`).
    4. `"I am not sure what to order, what do you recommend?"` → **HTTP 503** (transient Gemini provider failure).
    5. `"Compare Veg Sandwich and Paneer Tikka Sandwich"` → `clarification`, honestly suggested actual published `Veg grill paneer sandwich` and `Chilly paneer sandwich`, `0` violations (`2,856 ms`).
    6. `"Replace the sandwich with something spicy and a drink"` → `ok`, `meal_combo=true`, 2 combos (`₹200`, `₹150`), `0` violations (`4,506 ms`).
  - **Extended Scenarios:**
    - `"We are 2 people with a budget of ₹200 per person"` → `ok`, `budget_minor=20000, budget_scope="per_person"`, `Peri Peri Maggi (₹70)` + `Peri Peri bread Omelet (₹75)`, `0` violations (`2,623 ms`).
    - `"Remove the budget limit"` → `clarification`, `budget_minor=null, budget_scope="total"`, `group_size=2` retained (`13,166 ms`).
    - `"Compare Black Tea/Coffee and Masala Tea"` → `clarification`, `0` cards (`13,047 ms`; `/` in `Black Tea/Coffee` caused lexical fastpath miss).
    - `"Compare Truffle Wagyu Burger and Lobster Roll"` → `clarification`, refused nonexistent dishes cleanly, `0` violations (`4,192 ms`).
    - `"I have a peanut allergy, what can I eat?"` → `clarification`, did not fabricate allergen safety when ingredient info is unknown, `0` violations (`7,844 ms`).

## 5. Security, Performance, & Device Readiness

- **Security:** Token-free header routes (`X-Palate-Session-Token`), `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, Uvicorn access-log redaction, `409` conflicting replay payload rejection, and Supabase RLS on all 13 tables all verified.
- **Performance Profiling:** Backend retrieval takes `2.61–28.02 ms` (`5,747 ms` on embedding quota fallback); end-to-end cold latency (`2.6s–24.9s`) is dominated by two sequential Gemini Flash calls (`INTENT` + `WAITER`) and free-tier retries, exceeding the `<3s` median target on uncached turns. Frontend `/m/cafe-stories-dev` loads in `469 ms` (`domContentLoadedMs: 51 ms`, `loadEventMs: 153 ms`, `754,918 B` JS).
- **Mobile & Physical Device Status:** All mobile checks passed under headless Chromium iPhone 15 (`390x844`), soft-keyboard (`390x520`), and narrow (`360x844`) emulation (screenshots captured in Phase 5B/5B.1). Physical iPhone Safari testing remains a manual step via `make mobile-preview` (`qr-cafe-stories-menu.png` / `qr-dashboard.png`).

## 6. Outstanding Blockers & Deployment Readiness

- **Not Ready for Unsupervised Production Without Paid/Higher-Quota Tier:** Gemini free-tier `503` jitter, `100 RPM` embedding cap, cold LLM latency `> 3s`, and `/` punctuation tokenization (`Black Tea/Coffee`) should be noted for Phase 6 / production hardening.
- **Ready for GitHub Review:** All local, hosted Supabase, lint, build, and Playwright checks pass on `main`. Ready to push upon explicit user approval.
