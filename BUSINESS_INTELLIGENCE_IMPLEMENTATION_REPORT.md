# Business Intelligence, Menu Engineering & Reports — Implementation Report

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments`

---

## 1. Features Implemented

- **Dish Ingredient Costing & Menu Engineering (`bi_service.py`):**
  - Per-dish `dish_cost_profiles` table (unique `(restaurant_id, item_id)`, non-negative `ingredient_cost_minor`, RLS enabled).
  - Classifies costed dishes into **Stars**, **Plowhorses**, **Puzzles**, and **Dogs** using Kasavana & Smith's 70% popularity rule and integer average contribution margin.
  - Uncosted dishes marked `unclassified`. When zero dishes have costs, displays exact notice: `"Add dish costs to unlock margin analysis."` — never fabricates profitability metrics.
- **Deterministic Demand Forecasting (`forecasting.py`):**
  - Zero LLM calls; pure rolling 4-week day-of-week moving average with clamped ±25% trend adjustment and spread bounds.
  - Strictly gated on **≥14 distinct days** of genuine order history (returns `eligible: false` with limitation notice otherwise).
  - Explicitly marks outputs `is_estimate: true` with confidence tier (`low | medium | high`).
- **Grounded AI Business Insights (`ai_insights.py`):**
  - Reuses shared `resolve_intelligence_provider()` (existing Gemini/Groq credentials only).
  - Sliding-window rate limit (`6/hour` per restaurant in `app.state.insights_rate_limiter`) + 30-min in-memory cache keyed by facts hash.
  - Validates that every observation references a real `metric_key` from the deterministic SQL facts packet; transparently falls back to deterministic rule-based insights (`source: "deterministic_fallback"`) when provider is unavailable.
- **Downloadable Reports (`exports.py`):**
  - `GET /api/v1/restaurants/{restaurant_id}/analytics/export?category=revenue|items|tables|bills&format=csv|xlsx|pdf` (`Cache-Control: no-store`, `Referrer-Policy: no-referrer`).
  - CSV formula-injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`).
  - Reuses installed `openpyxl` (XLSX) and `pymupdf` (A4 landscape PDF). Zero external APIs.
- **Scheduled Reports (`scheduled_reports.py`):**
  - `scheduled_report_configs` & `scheduled_report_runs` tables (both RLS enabled) supporting `daily | weekly | monthly`, CRUD + `POST /run-now` execution audit tracking.
  - `delivery_mode = "in_app_archive"` — no unapproved paid email provider configured.

---

## 2. Files Created

- `backend/app/services/analytics/bi_service.py`
- `backend/app/services/analytics/forecasting.py`
- `backend/app/services/analytics/ai_insights.py`
- `backend/app/services/analytics/exports.py`
- `backend/app/services/analytics/scheduled_reports.py`
- `frontend/src/components/analytics/ReportsBiTab.tsx`

---

## 3. Verification

- `tests/test_analytics_and_bi.py`:
  - `test_sanitize_csv_cell_prevents_formula_injection`: **passed**.
  - `test_grounded_ai_insights_fallback_and_provider_validation`: **passed** (verified invented `metric_key` stripped).
  - `test_export_renderers_csv_xlsx_and_pdf`: **passed** (verified real CSV, XLSX via `openpyxl.load_workbook`, PDF via `pymupdf.open`).
  - `test_chef_role_blocked_on_analytics_bi_and_receipt_endpoints`: **passed** (`403` for `CHEF`).
- `frontend/tests/analytics-and-bi-ui.spec.ts`: **passed**; `analytics-reports-bi-1440.png` & `analytics-reports-bi-390.png` visually inspected (zero overflow).
- **Pending external CI:** `test_postgres_integration_analytics_rls_and_rbac` awaits CI Postgres 17.
