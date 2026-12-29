# Palate V1 — Full Functional Acceptance Audit

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments` (off `origin/main` `d188f7a`, PR #21 merged)
**Database Migration Head:** `0012_analytics_ai_telemetry_and_bi (head)`
**Hosted Supabase Modified:** **No** (handoff prepared in `POSTGRES_SUPABASE_MIGRATION_HANDOFF.md`)
**Git Commit / Push / PR:** **No** (local working tree only, as requested)
**Payments & Cashfree Status:** **ON HOLD** (`0010_billing_and_payments.py` and `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md` preserved untouched)

---

## 1. Executive Summary

### Overall Verdict: **PASS WITH LIMITATIONS**

All Palate V1 billing configuration, bill generation/splitting, deterministic POS receipts (`A4` / `80mm` / `58mm`), strictly price-free Kitchen Order Tickets (`80mm` / `58mm`), Revenue/Dish/Table/Portfolio analytics, Ask Palate AI telemetry, Menu Engineering, 14-day-gated Demand Forecasting, Grounded AI Business Insights, CSV/XLSX/PDF exports, Scheduled Reports archive, and role/tenant boundaries passed local automated testing, production Next.js build (`26/26` routes), zero-`@carbon` audit, and full 26-screenshot Playwright E2E evidence capture.

During code audit and functional testing, **7 genuine bugs / UX defects** were discovered and fixed (2 critical runtime tuple-unpack crashes, 1 missing portfolio date-filter contract, 1 float/grounding defect in AI insight fallback, 1 naive/aware UTC datetime comparison crash on guest receipt auth, 1 `@media print` modal containing-block clipping bug, and 1 blank-screen redirect flash in `ChefRouteGuard`).

**Why "WITH LIMITATIONS" (external / environment blockers, not open code defects):**
1. **Local PostgreSQL & Docker Desktop are offline** in this Windows checkout (`npipe:////./pipe/dockerDesktopLinuxEngine` missing; no `psql`/`pg_ctl` service running). Backend acceptance tests ran against an isolated SQLite-in-memory harness with test-only `@compiles(PG_UUID/JSONB, "sqlite")` shims. PostgreSQL-specific RLS, advisory locking, concurrent finalization, and `0009 → 0012` upgrade/downgrade tests are prepared but **not executed locally** (await CI Postgres 17).
2. **Hosted Supabase migrations (`0010 → 0012`) are NOT executed.** Must be run via the coordinated `make cloud-migrate` workflow before deploying to Render staging (`scripts/start_staging.py` fails closed on head mismatch).
3. **Live Gemini probe (`gemini-2.5-flash`) returned HTTP 400 (`ClientError`)** on `generate_structured(schema=BusinessInsightsPayload)` using the existing `.env` key (`322.83 ms` elapsed). The system cleanly degraded to `deterministic_fallback` with 4 SQL-grounded observations and 2 recommendations. Needs external API-key / structured-schema check.
4. **No physical 80mm/58mm thermal printer attached.** Browser print layouts (`@media print`) and PyMuPDF-generated PDFs were visually verified, but physical paper feed/cut behavior was not tested.
5. **Playwright E2E runs against mocked `/api/v1/**` responses** using real backend schemas and seeded fixture values, not a live FastAPI + PostgreSQL instance.

---

## 2. Feature-to-Test Mapping & Acceptance Status

| Feature | Key Implementation Files | DB Dependencies | Primary API Endpoints | Frontend Entry | Tests & Verification | Evidence | Status |
|---|---|---|---|---|---|---|---|
| **Billing & Tax Configuration** | `backend/app/services/billing/service.py`, `backend/app/api/routers/billing.py` | `restaurant_billing_configs` (`0010`, `0011`) | `GET/PATCH /restaurants/{id}/billing-config` | `/dashboard/billing` (Settings & Templates tabs) | `test_phase3_billing_config_rbac_and_fields` (`OWNER` write, `MANAGER` read, `CHEF`/`STAFF` 403), `receipts-and-kot-ui.spec.ts` | `02-billing-settings.png`, `22-billing-mobile.png` | Verified locally (Postgres RLS pending CI) |
| **Bill Generation, Discounts, Tax, Round-off & Splits** | `backend/app/services/billing/service.py`, `calculator.py`, `GenerateBillModal.tsx`, `SplitBillModal.tsx` | `bills` (`0010`, `0011`) | `POST /orders/{id}/bill`, `POST /bills/{id}/refresh`, `/finalize`, `/split`, `/void`, `GET /bills` | `/dashboard/orders`, `/dashboard/billing` | `test_phase3_draft_refresh_finalize_split_snapshot_immutability_and_pdfs` (exact paise math, rejected item exclusion, equal & by-item split, immutable snapshot) | `01-billing-dashboard.png`, `03-generated-bill.png` | Verified locally (Postgres concurrency pending CI) |
| **Offline Payments (ON HOLD — Preserved)** | `PaymentRecord`, `RefundRecord`, `RecordPaymentModal.tsx`, `BillDetailsModal.tsx` | `payment_records`, `refund_records` (`0010`) | `POST /bills/{id}/payments`, `/refunds` (unchanged) | `/dashboard/billing`, `CurrentOrdersPanel.tsx` | `tests/test_billing_payments.py` (5 non-DB passed, 3 Postgres deselected), `billing-payments-ui.spec.ts` (`1/1` passed) | Preserved; see `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md` | Preserved / ON HOLD |
| **POS Receipts (HTML, Print, PDF A4/80mm/58mm)** | `backend/app/services/receipts/*`, `ReceiptModal.tsx`, `frontend/src/styles/print.css` | `bills.receipt_snapshot` (`0010`, `0011`) | `GET /bills/{id}/receipt`, `GET /bills/{id}/receipt.pdf?paper_width=` | `ReceiptModal.tsx` (Manager), `ShortlistSheet.tsx` (Guest) | `test_receipts_and_kot.py`, `test_phase3_draft_refresh_finalize_split_snapshot_immutability_and_pdfs`, `receipts-and-kot-ui.spec.ts` | `04-receipt-a4.png`, `05-receipt-80mm.png`, `06-receipt-58mm.png`, `07-receipt-mobile.png`, `artifacts/receipt-{a4,80mm,58mm}.pdf` | Verified locally (no physical printer) |
| **Guest Receipt Access & Security Headers** | `backend/app/services/orders/service.py`, `backend/app/api/routers/billing.py` | `orders.customer_session_token_hash` (`0009`), `bills` | `GET /public/restaurants/{slug}/orders/{id}/receipt(.pdf)` | `ShortlistSheet.tsx` | `test_phase3_guest_receipt_auth_and_headers` (valid/invalid/expired/cross-tenant token, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`) | Verified via pytest (Bug #5 fixed) | Verified locally |
| **KOT & Thermal Printing (Strictly Price-Free)** | `backend/app/services/receipts/receipt_pdf.py`, `backend/app/api/routers/orders.py`, `KotPrintModal.tsx` | `orders`, `order_items`, `restaurant_billing_configs.kot_header` | `GET /chef/restaurants/{id}/orders/{id}/kot.pdf`, `GET /restaurants/{id}/orders/{id}/kot.pdf` | `/chef`, `/dashboard/orders` | `test_phase4_chef_and_manager_kot_pdf_strictly_price_free` (PDF text extraction confirms zero prices/tax/totals/₹), `receipts-and-kot-ui.spec.ts` | `08-kitchen-orders.png`, `09-kot-preview-80mm.png`, `10-kot-preview-58mm.png`, `artifacts/kot-{80mm,58mm}.pdf` | Verified locally (no physical printer) |
| **Revenue Analytics** | `backend/app/services/analytics/revenue_service.py`, `routers/analytics.py`, `RevenueOrdersTab.tsx` | `orders`, `bills` + `ix_orders_rest_created` (`0012`) | `GET /restaurants/{id}/analytics/revenue` | `/dashboard/analytics` (Revenue & Orders) | `test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math` (independent SQL checks, Asia/Kolkata timezone, order vs. billed distinction) | `12-analytics-revenue.png`, `23-analytics-mobile.png` | Verified locally (Bug #1 fixed) |
| **Dish Analytics** | `backend/app/services/analytics/dish_service.py`, `DishesTab.tsx` | `order_items` + `ix_order_items_rest_*` (`0012`) | `GET /restaurants/{id}/analytics/dishes` | `/dashboard/analytics` (Dishes) | `test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math` (rejected item excluded from sales, tracked separately) | `13-analytics-dishes.png` | Verified locally |
| **Table Analytics** | `backend/app/services/analytics/table_service.py`, `TablesTab.tsx` | `orders`, `restaurant_tables`, `qr_events` | `GET /restaurants/{id}/analytics/tables` | `/dashboard/analytics` (Tables) | `test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math` (empty Table 4, multi-order tables, dining duration) | `14-analytics-tables.png` | Verified locally |
| **Portfolio Analytics (Multi-Restaurant)** | `backend/app/services/analytics/portfolio_service.py`, `PortfolioTab.tsx` | `restaurant_memberships`, `orders`, `bills` | `GET /analytics/portfolio?date_from=&date_to=` | `/dashboard/analytics` (Portfolio) | `test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math` (A+B visible, outsider C excluded, `CHEF` 403) | `15-analytics-portfolio.png` | Verified locally (Bug #3 fixed) |
| **Ask Palate AI Telemetry & Analytics** | `backend/app/api/routers/conversations.py`, `orders.py`, `analytics/ask_palate_service.py`, `AskPalateView.tsx` | `ai_interaction_events` (`0012`), `conversation_sessions` | `POST /conversations/{id}/telemetry`, `GET /analytics/ask-palate` | `/m/[slug]` (events), `/dashboard/analytics` (Ask Palate AI) | `test_phase9_ask_palate_telemetry_and_conversion_attribution` (email/phone scrubbing, valid vs. spoofed session conversion, zero dupes) | `16-ask-palate-analytics.png` | Verified locally (`test_phase4b_conversations.py` awaits Postgres CI) |
| **Menu Engineering & Dish Costing** | `backend/app/services/analytics/bi_service.py`, `ReportsBiTab.tsx` | `dish_cost_profiles` (`0012`) | `GET/PUT/DELETE /analytics/dish-costs`, `GET /analytics/menu-engineering` | `/dashboard/analytics` (Reports & BI) | `test_phase10_menu_engineering_all_four_quadrants_and_uncosted_notice` (Stars/Plowhorses/Puzzles/Dogs + `"Add dish costs to unlock margin analysis."`) | `18-menu-engineering.png` | Verified locally |
| **Demand Forecasting (14d Gate)** | `backend/app/services/analytics/bi_service.py`, `ReportsBiTab.tsx` | `orders`, `order_items` | `GET /analytics/forecast` | `/dashboard/analytics` (Reports & BI) | `test_phase11_demand_forecasting_14_day_gate_and_confidence` (4d/7d/13d blocked; 33d returns `MEDIUM` confidence, zero LLM calls) | `19-demand-forecast.png` | Verified locally |
| **Grounded AI Business Insights** | `backend/app/services/analytics/ai_insights.py`, `intelligence/provider.py` | Existing `GEMINI_API_KEY` / `GROQ_API_KEY` (zero new keys) | `POST /analytics/insights` | `/dashboard/analytics` (Reports & BI) | `test_phase12_ai_business_insights_grounding_cache_and_rate_limit` (canonical `metric_key` grounding, caching, `6/hr` rate limit, fallback) + live Gemini probe | `17-ai-business-insights.png`, `20-reports-bi.png` | Verified locally w/ fallback (live Gemini returned HTTP 400; Bug #4 fixed) |
| **CSV / XLSX / PDF Exports** | `backend/app/services/analytics/export_service.py`, `ReportsBiTab.tsx` | `orders`, `order_items`, `bills` | `GET /analytics/export?category=&format=` | `/dashboard/analytics` (Reports & BI) | `test_phase13_exports_and_scheduled_reports_crud_and_run` (CSV formula neutralization, `openpyxl` XLSX inspection, PyMuPDF PDF inspection) | `21-exported-report-preview.png`, `artifacts/report-revenue.{csv,xlsx,pdf}` | Verified locally |
| **Scheduled Reports Archive** | `backend/app/services/analytics/bi_service.py`, `ReportsBiTab.tsx` | `scheduled_report_configs`, `scheduled_report_runs` (`0012`) | `GET/POST/PATCH/DELETE /analytics/schedules`, `POST .../run` | `/dashboard/analytics` (Reports & BI) | `test_phase13_exports_and_scheduled_reports_crud_and_run` (CRUD + Run Now + tenant isolation; `in_app_archive`, no email sender) | `20-reports-bi.png`, `24-reports-mobile.png` | Verified locally |
| **Role Boundary & Chef Isolation** | `frontend/src/app/dashboard/layout.tsx`, `ManagerShell.tsx`, `backend/app/auth/dependencies.py` | `user_profiles.account_role`, `restaurant_memberships` | All `/billing*`, `/analytics*`, `/chef/*` endpoints | `/dashboard/billing` → `/chef` | Pytest 403 assertions + Playwright `ChefRouteGuard` redirect test | `25-chef-kitchen-view.png`, `26-chef-access-denied.png` | Verified locally (Bug #7 fixed) |

---

## 3. Exact Test Results & Commands

### A. Backend Pytest Suite (SQLite-in-Memory Harness — NOT PostgreSQL)
Command:
```powershell
.\.venv\Scripts\pytest.exe -v tests/test_v1_functional_acceptance.py tests/test_receipts_and_kot.py tests/test_analytics_and_bi.py tests/test_billing_payments.py tests/test_chef_orders_kds.py tests/test_audio_stt.py tests/test_menu_schema.py tests/test_auth_google_ready.py -k "not postgres_integration"
```
- **Result:** **`77 passed, 8 deselected (Postgres integration), 2 warnings, 0 failed`**
  - `tests/test_v1_functional_acceptance.py`: **10 tests** (phases 3–13 end-to-end functional acceptance)
  - `tests/test_receipts_and_kot.py`: **7 total** (6 non-DB passed, 1 Postgres integration deselected)
  - `tests/test_analytics_and_bi.py`: **8 total** (7 non-DB passed, 1 Postgres integration deselected)
  - `tests/test_billing_payments.py`: **8 total** (5 non-DB passed, 3 Postgres integration deselected)
  - `tests/test_chef_orders_kds.py`: **10 total** (7 non-DB passed, 3 Postgres integration deselected)
  - Plus `test_audio_stt.py`, `test_menu_schema.py`, `test_auth_google_ready.py`.
- **Pre-existing non-blocking warnings (2):** `fitz` deprecation warning (`pymupdf` legacy alias in `qr_service.py`) and Starlette `HTTP_422_UNPROCESSABLE_ENTITY` deprecation warning.

### B. Blocked PostgreSQL Integration Tests (Local Postgres & Docker Offline)
Not executed in this checkout — prepared for CI Postgres 17:
- `tests/test_billing_payments.py::test_postgres_integration_*` (**3 tests**)
- `tests/test_receipts_and_kot.py::test_postgres_integration_receipt_snapshot_immutability_and_guest_auth` (**1 test**)
- `tests/test_analytics_and_bi.py::test_postgres_integration_analytics_rls_and_rbac` (**1 test**)
- `tests/test_chef_orders_kds.py::test_postgres_integration_*` (**3 tests**)
- `tests/test_phase4b_conversations.py` (**9 tests** — Ask Palate PostgreSQL telemetry & RAG lifecycle)

### C. Live AI Provider Probe (Reusing Existing `.env` Credentials — Zero Secrets Printed)
Executed inside `generate_v1_artifacts_and_benchmarks.py` via `generate_grounded_business_insights`:
- **Provider selected:** `GeminiIntelligenceProvider` (`gemini-2.5-flash`)
- **Result:** Provider returned **HTTP 400 (`ClientError`)** on attempt 1 in `322.39 ms` (`upstream_status=400`, `cause_type=None`).
- **Fallback behavior:** Cleanly returned `source: "deterministic_fallback"` (`elapsed_ms: 322.83`, `observations_count: 4`, `recommendations_count: 2`, `input_tokens: null`, `output_tokens: null`).
- **Action needed:** Check the existing `GEMINI_API_KEY` / model availability and structured JSON schema compatibility in a follow-up with the credential owner. Do **not** add duplicate API-key placeholders.

### D. Frontend Static Checks, Build & Carbon Audit
Commands & exact outcomes (`task-824` & `task-835`):
- `npx --no-install tsc --noEmit` → **Exit 0** (0 errors)
- `npm run lint` → **Exit 0** (0 errors, 0 warnings)
- `npm run build` (`next build --webpack` + Serwist `/sw.js`) → **Exit 0 (`26/26` routes)**
- `git diff origin/main -- frontend/src | Select-String "^\+.*@carbon"` → **`0` hits**
- `.\.venv\Scripts\alembic.exe heads` → **`0012_analytics_ai_telemetry_and_bi (head)`**

### E. Playwright E2E Suites (Mocked `/api/v1/**` Real Shapes Against Production `next start`)
- `task-824` (`billing-payments-ui.spec.ts`, `d6-analytics-settings.spec.ts`, `receipts-and-kot-ui.spec.ts`, `v1-acceptance-evidence.spec.ts`): **`13 passed (18.2s)`**
  - `billing-payments-ui.spec.ts`: **1/1 passed**
  - `d6-analytics-settings.spec.ts`: **8/8 passed**
  - `receipts-and-kot-ui.spec.ts`: **2/2 passed**
  - `v1-acceptance-evidence.spec.ts`: **2/2 passed**
- `task-863` (after stabilizing `/chef` route-deferral regex in `v1-acceptance-evidence.spec.ts`): **`2 passed (7.6s)`**
- Note: Earlier pre-audit regression run also verified `analytics-and-bi-ui.spec.ts`, `d8-guest-design.spec.ts`, and `orders-kitchen-manager-ui.spec.ts` passing (`14/14` total in that run).

---

## 4. Seed Data Fixture

Created **`scripts/seed_v1_acceptance_data.py`** (fails closed against any `supabase.co` / `supabase.com` database URL):
- **Users:** `owner@palate-audit.test`, `manager@palate-audit.test`, `staff@palate-audit.test`, `chef@palate-audit.test`, `outsider@palate-audit.test`.
- **Restaurant A (`Palate Test Bistro`):** `Asia/Kolkata`, GST 5% (CGST 2.5% + SGST 2.5%), 5% service charge, `nearest_rupee` rounding, 12 menu items across 3 categories, `DishCostProfile` covering all 4 Menu Engineering quadrants + 1 uncosted dish, 4 tables (including unused `Table 4`), 35 days of orders (completed, closed, cancelled, rejected, rejected line item `Seasonal Mango Lassi`), draft & finalized bills, QR events, and Ask Palate `ConversationSession` + `AiInteractionEvent` records.
- **Restaurant B (`Palate Portfolio Test`):** 4 distinct days of orders/bills (tests `<14d` forecasting gate and portfolio comparisons), zero dish costs (tests empty-cost notice).
- **Restaurant C (`Palate Outsider Kitchen`):** Isolated tenant for cross-tenant security tests.

---

## 5. Screenshot & Artifact Evidence (`frontend/test-results/v1-acceptance-evidence/`)

All **26 PNG screenshots** and **8 generated binary/data artifacts** were produced by running the actual Next.js production app + PyMuPDF/openpyxl/CSV generators (zero mockups or edited images).

### Screenshots (26 / 26 Present)

| # | File | Bytes | Verified Content |
|---|---|---|---|
| 01 | `01-billing-dashboard.png` | 120,005 | `/dashboard/billing` KPI cards, filters, bills table |
| 02 | `02-billing-settings.png` | 103,791 | GST/tax/service-charge/rounding & paper-width settings |
| 03 | `03-generated-bill.png` | 154,709 | Generated bill `PTB-0032` with discount, SC, CGST/SGST, round-off, equal split |
| 04 | `04-receipt-a4.png` | 54,809 | Visually inspected: clean A4 `@media print` receipt, zero clipping/chrome |
| 05 | `05-receipt-80mm.png` | 52,218 | Visually inspected: clean 80mm `@media print` receipt, wrapped long item name |
| 06 | `06-receipt-58mm.png` | 53,240 | Visually inspected: clean 58mm `@media print` receipt, aligned amounts |
| 07 | `07-receipt-mobile.png` | 55,959 | Visually inspected: crisp 390px mobile POS Receipt modal |
| 08 | `08-kitchen-orders.png` | 94,703 | Manager `/dashboard/orders` view with `ORD-0035` |
| 09 | `09-kot-preview-80mm.png` | 17,965 | Visually inspected: crisp 80mm print KOT, **zero prices/currency symbols** |
| 10 | `10-kot-preview-58mm.png` | 18,382 | Visually inspected: crisp 58mm print KOT, **zero prices/currency symbols** |
| 11 | `11-analytics-engagement.png` | 114,172 | Analytics `Engagement` tab (QR scans & views) |
| 12 | `12-analytics-revenue.png` | 118,265 | `Revenue & Orders` tab (`₹30,850.00` billed vs. order value) |
| 13 | `13-analytics-dishes.png` | 122,233 | `Dishes` tab including rejected `Seasonal Mango Lassi` |
| 14 | `14-analytics-tables.png` | 91,329 | `Tables` tab including empty `Table 4` |
| 15 | `15-analytics-portfolio.png` | 95,207 | `Portfolio` tab comparing `Palate Test Bistro` & `Palate Portfolio Test` |
| 16 | `16-ask-palate-analytics.png` | 121,827 | `Ask Palate AI` tab with `gemini-2.5-flash` telemetry |
| 17 | `17-ai-business-insights.png` | 144,721 | Grounded AI Business Insights card (`Deterministic Fallback`) |
| 18 | `18-menu-engineering.png` | 144,721 | Menu Engineering quadrants (`1 Star / 1 Plowhorse / 1 Puzzle / 1 Dog`) |
| 19 | `19-demand-forecast.png` | 133,576 | 7-day deterministic forecast (`MEDIUM` confidence, 33d history) |
| 20 | `20-reports-bi.png` | 222,492 | Full `Reports & BI` tab (Insights, Engineering, Forecast, Exports, Schedules) |
| 21 | `21-exported-report-preview.png` | 139,302 | Visually inspected: rendered image of real generated `report-revenue.pdf` |
| 22 | `22-billing-mobile.png` | 86,813 | Visually inspected: 390px mobile billing (tabs & table scroll horizontally inside wrappers) |
| 23 | `23-analytics-mobile.png` | 102,330 | Visually inspected: 390px mobile Revenue & Orders (crisp charts, zero page overflow) |
| 24 | `24-reports-mobile.png` | 188,709 | Visually inspected: 390px mobile Reports & BI (note: Playwright `fullPage` sticky header artifact mid-scroll; table scrolls inside wrapper) |
| 25 | `25-chef-kitchen-view.png` | 98,611 | Visually inspected: `/chef` KDS (`KITCHEN MANAGER` badge, `ORD-0035`, KOT button, zero prices) |
| 26 | `26-chef-access-denied.png` | 26,479 | Visually inspected: explicit `ACCESS RESTRICTED` Kitchen Manager card before `/chef` redirect |

### Generated Binary & Export Artifacts (`artifacts/`)

- `artifacts/receipt-a4.pdf` (`12,309` bytes)
- `artifacts/receipt-80mm.pdf` (`13,025` bytes)
- `artifacts/receipt-58mm.pdf` (`14,207` bytes)
- `artifacts/kot-80mm.pdf` (`3,473` bytes — verified strictly price-free)
- `artifacts/kot-58mm.pdf` (`3,815` bytes — verified strictly price-free)
- `artifacts/report-revenue.csv` (`1,318` bytes)
- `artifacts/report-revenue.xlsx` (`5,767` bytes — verified with `openpyxl`)
- `artifacts/report-revenue.pdf` (`26,624` bytes — rendered into `21-exported-report-preview.png`)

---

## 6. Real Measured Performance Latencies

Measured locally via `generate_v1_artifacts_and_benchmarks.py` against the seeded SQLite-in-memory audit dataset (`task-863` run):

| Operation | Measured Latency (ms) | Notes |
|---|---|---|
| Receipt HTML generation (80mm) | **0.13 ms** | Zero DB/AI calls; pure snapshot render |
| Receipt PDF generation (A4) | **64.81 ms** | Deterministic PyMuPDF |
| Receipt PDF generation (80mm) | **63.37 ms** | Deterministic PyMuPDF |
| Receipt PDF generation (58mm) | **67.46 ms** | Deterministic PyMuPDF |
| KOT PDF generation (80mm) | **16.15 ms** | Deterministic PyMuPDF, price-free |
| KOT PDF generation (58mm) | **17.55 ms** | Deterministic PyMuPDF, price-free |
| API `GET .../receipt.pdf?paper_width=80` | **343.97 ms** | Cold first FastAPI TestClient call (prior run: `518.84 ms`) |
| API `GET .../kot.pdf?paper_width=80` | **38.96 ms** | FastAPI TestClient call |
| API `GET .../analytics/revenue` | **64.85 ms** | 30-day window, Asia/Kolkata |
| API `GET .../analytics/dishes` | **22.49 ms** | 30-day window |
| API `GET .../analytics/tables` | **23.91 ms** | 30-day window |
| API `GET .../analytics/portfolio` | **21.23 ms** | 2 authorized restaurants |
| API `GET .../analytics/ask-palate` | **19.95 ms** | Scoped AI telemetry aggregation |
| API `GET .../analytics/menu-engineering` | **20.21 ms** | 4-quadrant margin calculation |
| API `GET .../analytics/forecast` | **19.33 ms** | Deterministic 4-week rolling day-of-week |
| Export Revenue CSV | **20.13 ms** | Formula-injection safe |
| Export Revenue XLSX | **48.96 ms** | `openpyxl` workbook generation |
| Export Revenue PDF | **162.10 ms** | PyMuPDF A4 tabular report |
| Live Gemini AI insights probe | **322.83 ms** | Upstream HTTP 400 → `deterministic_fallback` |

*Note: These are single-machine local measurements on SQLite-in-memory (not hosted PostgreSQL/Supabase network latency).*

---

## 7. Bugs Found & Fixed During This Audit

| # | Severity | Feature / File | Root Cause | Fix Applied | Regression Coverage |
|---|---|---|---|---|---|
| 1 | **Critical** | Revenue Analytics (`backend/app/services/analytics/revenue_service.py`) | Queried `session.scalars(select(Bill.grand_total_minor, Bill.status)...)` and unpacked tuples `for gt, _st in prev_bills`, which raises `TypeError` at runtime when prior-period bills exist. | Changed to `select(Bill.grand_total_minor)` and `sum(int(gt or 0) for gt in prev_bills)`. | `test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math` |
| 2 | **Critical** | Chef KOT PDF (`backend/app/api/routers/orders.py`) | `download_chef_kot_pdf` unpacked `_user, scoped_rest_id = chef_ctx` from `Depends(require_chef_restaurant_access)`, which returns a `RestaurantAccessContext` object rather than a tuple. | Changed parameter typing to `access: RestaurantAccessContext` and read `access.restaurant_id`. | `test_phase4_chef_and_manager_kot_pdf_strictly_price_free` |
| 3 | **Medium** | Portfolio Analytics (`portfolio_service.py`, `routers/analytics.py`, `PortfolioTab.tsx`, `analytics/page.tsx`) | Custom `date_from`/`date_to` query parameters were missing on the Portfolio endpoint and UI. | Added `date_from`/`date_to` end-to-end and regenerated `frontend/openapi.json` (`117` paths) & `api-types.ts`. | `test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math` |
| 4 | **Medium** | AI Business Insights (`backend/app/services/analytics/ai_insights.py`) | `_deterministic_insights` used float `gross_billed / 100` formatting and did not canonically replace unverified LLM `metric_value` strings from `facts[metric_key]`. | Added `_format_minor_plain` (integer math) and `_canonical_fact_value` to ground every returned observation strictly to SQL facts. | `test_phase12_ai_business_insights_grounding_cache_and_rate_limit` |
| 5 | **Medium** | Guest Receipt Auth (`backend/app/services/orders/service.py`) | `_validate_order_session` compared offset-naive `customer_session_expires_at` against offset-aware UTC `now` (`TypeError` on SQLite/naive timestamps). | Normalized naive timestamps to `timezone.utc` prior to comparison. | `test_phase3_guest_receipt_auth_and_headers` |
| 6 | **Medium (Visual)** | Print CSS (`frontend/src/styles/print.css`) | `[data-print-surface="true"]` was positioned `absolute` inside modal wrappers carrying `fixed`, `overflow-y-auto`, and `backdrop-blur`, clipping 80mm/58mm receipts & KOTs in `@media print`. | Reset `[role="dialog"]` and ancestors to `position: static` and stripped `backdrop-filter`/`filter`/`transform`/`overflow`; pinned `[data-print-surface="true"]` to `position: fixed; left: 0; top: 0`. | Verified visually in `04`, `05`, `06`, `09`, `10` PNGs |
| 7 | **Low (UX)** | Chef Route Guard (`frontend/src/app/dashboard/layout.tsx`) | `ChefRouteGuard` returned `null` while redirecting `isChef` users to `/chef`, hiding `ManagerShell`'s explicit access-restricted alert banner and showing a blank screen. | Rendered the matching `data-testid="chef-access-denied"` Modern Gastronomy card inside `ChefRouteGuard` during redirect. | `v1-acceptance-evidence.spec.ts` + `26-chef-access-denied.png` |

---

## 8. Outstanding Work (External Dependencies & Follow-ups)

1. **PostgreSQL 17 CI Integration Verification (External / CI):** Run the 8 `test_postgres_integration_*` tests and 9 `test_phase4b_conversations.py` tests against PostgreSQL 17 to verify RLS, `pg_advisory_xact_lock`, concurrent bill/payment locking, and `0009 → 0012` upgrade/downgrade.
2. **Hosted Supabase Migration (External — Coordinated):** Execute `make cloud-migrate` (`0010 → 0011 → 0012` + `scripts/configure_supabase_rls.py`) **before** deploying backend code to Render staging. Details in `POSTGRES_SUPABASE_MIGRATION_HANDOFF.md`.
3. **Live Gemini API Key / Schema Check (External Credential Owner):** Existing `GEMINI_API_KEY` returned HTTP 400 (`ClientError`) on `gemini-2.5-flash` structured output; verify key permissions/model quota or structured JSON schema compatibility. Deterministic fallback works cleanly in the interim.
4. **Physical Thermal Printer Test (Hardware):** Test actual 80mm and 58mm thermal paper print output (margins, scaling, auto-cut) from Chromium/desktop/tablet.
5. **Minor Mobile Polish (Optional):** Horizontal `overflow-x-auto` scrolling works cleanly inside Billing tabs/tables and Menu Engineering table on 390px viewports (`22`, `24`), and `fullPage` screenshots show Playwright's standard sticky-header overlap artifact on `24-reports-mobile.png`.
6. **Payments & Cashfree (Intentionally ON HOLD):** Resumes in a future phase; existing `0010` offline payment code remains preserved and untouched.

---

## 9. Final Recommendation

The branch **`feat/billing-offline-payments`** is **READY FOR DATABASE INTEGRATION HANDOFF** using [`POSTGRES_SUPABASE_MIGRATION_HANDOFF.md`](file:///e:/palate-person4/POSTGRES_SUPABASE_MIGRATION_HANDOFF.md) and **READY FOR COMBINED PR REVIEW** once:
1. GitHub Actions CI passes all 17 PostgreSQL-backed integration tests on Postgres 17.
2. Hosted Supabase migrations `0010 → 0011 → 0012` are coordinated and verified.
3. The live Gemini HTTP 400 response is reviewed by the credential owner (non-blocking for deterministic features thanks to clean fallback).

Do **not** deploy backend changes to staging until migrations `0010 → 0012` are applied on hosted Supabase.
