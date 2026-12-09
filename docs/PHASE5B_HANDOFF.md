# Palate — Phase 5B: Customer Experience Testing & Refinement Report

**Branch:** `antigravity/phase5b-customer-quality`  
**Worktree:** `/Users/surajnayak/palate-phase5b-customer-quality`  
**Date:** 2026-12-09

## 1. Live Full-Stack Evaluation Findings (`cafe-stories-dev`, 273 dishes, iPhone 15 `390x844`)

Executed against live FastAPI + PostgreSQL (`palate_dev`) + Next.js production build + Gemini `gemini-2.5-flash` (with `SSL_CERT_FILE` set to `certifi.where()` for `uv` Python 3.12 on macOS):

| Turn | Customer Scenario | Latency | Outcome & Usability Finding |
| --- | --- | --- | --- |
| 1 | `"Suggest affordable snacks under ₹100"` | `2656 ms` | **Backend defect found:** Gemini extracted `budget_minor: 100` (rupees) instead of `10000` (paise), causing ₹1 filtering and zero matches. |
| 2 | `"We are 3 people, one is vegetarian"` | `5678 ms` | Retained stale `budget_minor` (`₹1`) from Turn 1 across a new group request; UI showed `Budget ₹8 (total)` after Turn 3. |
| 3 | `"Our total budget is ₹800"` | `2644 ms` | Same paise/rupees scale mismatch (`budget_minor: 800` → `₹8`) in backend intent extraction. |
| 4 | `"I am not sure what to order, what do you recommend?"` | `3142 ms` | Returned clarification text without quick-action recovery chips when `clarification_options` was empty. |
| 5 | `"Compare Veg Sandwich and Paneer Tikka Sandwich"` | `3656 ms` | Blocked by retained stale constraints from earlier turns. |
| 6 | `"Replace the sandwich with something spicy and a drink"` | `3168 ms` | Blocked by retained stale constraints; zero console/page errors throughout all 6 turns. |

### Key Usability & Product Findings
1. **Backend Budget Unit Extraction (Codex Coordination):** `INTENT_SYSTEM_PROMPT` / `ExtractedTurnIntent` needs explicit minor-unit (`paise`, i.e., `₹800 -> 80000`) enforcement or deterministic post-scaling so `"₹800"` is never interpreted as `₹8` (`800` paise).
2. **Stale Preference Recovery (Fixed in Frontend):** Customers switching topics needed one-tap removal on **all** active preference chips (`Budget`, `Taste`, `Include`, `diners`) and fallback `"Start Fresh"` / `"Browse Menu"` chips on empty-recommendation clarification turns.
3. **Reconnect Reload Disruption (Fixed in Frontend):** Serwist's default `reloadOnOnline: true` reloaded `/m/[slug]` when connectivity returned, closing `AskPalateView` mid-conversation. Disabled `reloadOnOnline: false` in `frontend/next.config.ts` while preserving TanStack Query `online` refetching.
4. **Header Badge Wrapping & Sub-Header Clutter (Fixed in Frontend):** `Table T5` wrapped onto two lines at `390px` width (`shrink-0 whitespace-nowrap` fixed), and the redundant `← Menu | Ask Palate` sub-bar was replaced with a slim `AI Waiter · Verified against live menu` bar.
5. **macOS `uv` Python TLS Trust (Ops Note):** Running `uvicorn` with `uv` Python 3.12 requires `SSL_CERT_FILE=$(.venv/bin/python -c "import certifi; print(certifi.where())")` so Gemini HTTPS calls verify against `certifi`'s root bundle without disabling TLS verification.

## 2. Dashboard Usability Findings (Verified via Playwright E2E)

Verified end-to-end via `auth-and-onboarding.spec.ts`, `ingestion-and-review.spec.ts`, and `menu-editor-and-publish.spec.ts`:
- Staff can onboard, import CSV/JSON menus, resolve ambiguous mappings, edit prices/availability/variants/combos, handle `409` conflicts without losing unsaved modal input, publish revisions, generate QR codes, and propagate updates to `/m/[slug]`.
- **Minor friction observed:** `dashboard/qr/page.tsx` still triggers a Next.js ESLint `@next/next/no-img-element` warning; `Scoped` live availability updates remain the fastest path for 86'ing items without publishing draft edits.

## 3. Frontend Performance Measurements (`/m/cafe-stories-dev`, 273 items, `390x844`)

| Metric | Before Refinement | After Refinement |
| --- | --- | --- |
| DOMContentLoaded | `48 ms` | `51 ms` |
| Load Event | `141 ms` | `153 ms` |
| First Menu Heading Visible | `470 ms` | `469 ms` |
| Transferred JS (`/_next/static/*.js`) | `748,524 B` (10 chunks) | `754,918 B` (12 lazy-split chunks via `next/dynamic`) |
| Search Filter Response (`"Sandwich"`) | `59 ms` | `—` |

*Optimizations applied:* `next/dynamic` (`ssr: false`) for `AskPalateView`, `DishDetailSheet`, and `ShortlistSheet`, plus `[content-visibility:auto] [contain-intrinsic-size:1px_240px]` on category sections for smooth scrolling across 273 dishes.

## 4. Physical iPhone Testing Checklist & Commands

> **Emulation vs. Physical Device:** All automated checks above ran in headless Chromium at iPhone 15 viewport (`390x844`). Physical iPhone Safari testing requires running `make mobile-preview` on the same Wi-Fi network.

1. **Launch LAN Preview (from repo root):**
   ```sh
   export SSL_CERT_FILE=$(.venv/bin/python -c "import certifi; print(certifi.where())")
   make mobile-preview
   ```
   - Current detected LAN IP: `10.102.25.104` (updates automatically per Wi-Fi session)
   - Customer Menu QR URL: `http://10.102.25.104:3000/m/cafe-stories-dev` (PNG: `.cache/mobile-preview/qr-cafe-stories-menu.png`)
   - Dashboard QR URL: `http://10.102.25.104:3000/login` (PNG: `.cache/mobile-preview/qr-dashboard.png`)
2. **HTTPS PWA Preview (for iOS Add-to-Home-Screen & Service Worker testing):**
   ```sh
   make pwa-https-preview
   # In a second terminal:
   cloudflared tunnel --url http://127.0.0.1:3000
   ```
   (`PALATE_ENABLE_DEV_AUTH=false` is enforced in `pwa-https-preview` so dev auth is never exposed.)
3. **Manual iPhone Safari Verification Checklist:**
   - [ ] Scan `qr-cafe-stories-menu.png` with iPhone Camera -> opens `/m/cafe-stories-dev`.
   - [ ] Verify `Table` badge stays single-line, category scrolling is smooth, and dark mode toggles cleanly.
   - [ ] Open `DishDetailSheet`, select variant/add-ons, add to Shortlist, and verify bottom bar safe-area padding above home indicator.
   - [ ] Open `Ask Palate`, test soft keyboard focus & `Enter` submission, verify chips can be cleared, and verify Airplane Mode shows the offline banner without crashing.
