# Palate — Phase 5B.1 Customer Acceptance Report

**Date:** 2026-12-09  
**Branch:** `main` (`e62d06e` + Phase 5B.1 UI/test refinements)  
**Viewport Tested:** iPhone 15 (`390x844`, plus `390x520` soft-keyboard simulation in headless Chromium)

---

## 1. Passed Checks

| Check | Result | Notes |
| --- | --- | --- |
| `make mobile-preview` & QR generation | **PASS** | Live on `http://10.102.25.104:3000/m/cafe-stories-dev` (`HTTP 200`) and `:8000/health` (`HTTP 200`); QR PNGs generated in `.cache/mobile-preview/`. |
| Dark mode toggle (`phase5b1-01-dark-menu.png`) | **PASS** | Crisp dark palette (`#1E1B18` cards, `#F5F0E8` ink) with zero contrast issues. |
| Mobile keyboard, `Shift+Enter`, `Enter`, & composer layout (`phase5b1-02-soft-keyboard.png`) | **PASS** | `Shift+Enter` inserts newline; `Enter` submits; composer stays unobstructed at `390x520`. |
| Shortlist persistence across reload | **PASS** | Scoped `localStorage` shortlist (`Masala Tea`, ₹25) survived full page reload. |
| Conversation restoration & `New Chat` reset | **PASS** | Restored multi-turn messages from `sessionStorage` + backend on reload; `New Chat` reset cleanly. |
| Session expiry (`410`) notice (`ask-palate-ui.spec.ts`) | **PASS** | Added dismissible amber banner clearly informing customer that previous session expired and earlier preferences were cleared; verified via Playwright (`5.0s`). |
| Hydration & console cleanliness (`acceptance_eval.mjs`) | **PASS** | Fixed SSR/reload hydration mismatch (`cachedEnvelope` now loads on mount); `0` pageerrors and `0` console errors. |
| `npm run lint` | **PASS** | `0` errors (`1` pre-existing `<img>` warning in `dashboard/qr/page.tsx`). |

## 2. Failed / Blocked Checks (Recommendation Usefulness)

| Check | Result | Root Cause & Recommendation Comparison |
| --- | --- | --- |
| Live 6 Cafe Stories scenarios (Turns 1–6) | **BLOCKED (Backend)** | All 6 turns returned clarification/fallback text with `0` recommendation cards (`392 ms–8226 ms`). Because Codex's backend currency/context fixes are not yet merged, Gemini still extracts `budget_minor` in rupees (`100` → ₹1, `800` → ₹8) and retains stale constraints across unrelated turns. |
| Preference-removal chips vs live backend state | **PARTIAL** | Frontend `clearChip` click fires the natural-language removal prompt cleanly (`preferenceChipRemovalTriggered: true`), but live backend usefulness could not be verified until Codex's intent/context fix lands. |
| Physical iPhone Safari verification | **READY / MANUAL** | Browser emulation passed; physical iPhone Safari walkthrough awaits user scan of `.cache/mobile-preview/qr-cafe-stories-menu.png` on Wi-Fi (`10.102.25.104`). |

## 3. Screenshots Captured (iPhone 15 `390x844` / `390x520`)

- Dark mode menu: `phase5b1-01-dark-menu.png`
- Soft-keyboard + top-bar shortlist pill: `phase5b1-02-soft-keyboard.png`
- Live multi-turn Ask Palate with `Start Fresh` / `Browse Menu` recovery chips: `phase5b1-03-live-turn3.png`

## 4. Outstanding Dependencies

1. **Codex Backend Fixes (Pending):**
   - Normalize `budget_minor` to minor units (paise, e.g., `₹800 -> 80000`) and clear/scope incompatible constraints when switching between unrelated dining requests.
   - Re-run the 6 Cafe Stories scenarios once Codex's branch is merged to verify live recommendation usefulness (`0` violations + relevant dish/meal/comparison cards).
2. **Disk Space Notice:** `/System/Volumes/Data` is at `100%` capacity (`1.0Gi` free); cleaning unused Phase 4C/5B worktrees or `.next` caches is recommended before running additional production builds.
