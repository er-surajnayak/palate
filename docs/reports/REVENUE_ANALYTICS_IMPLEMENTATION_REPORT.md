# Revenue, Dish, Table & Portfolio Analytics — Implementation Report

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments`

---

## 1. Features Implemented

- **Timezone-aware windowing (`timezone_utils.py`):** Uses restaurant-local timezone (`ZoneInfo`, defaulting to `Asia/Kolkata`) for inclusive date windows (`7 / 30 / 90 days` + `Custom` date picker) and equal-length prior-period comparisons.
- **Revenue & Orders analytics (`revenue_service.py`):**
  - Strictly distinguishes **Order Value** (non-rejected orders), **Gross/Net Finalized Billed Revenue** (non-void finalized bills), and **Existing Recorded Payment Collections** (reads existing `payment_records` minus `refund_records` with explicit hold notice — never classifies unbilled orders as confirmed revenue).
  - Daily, weekly, monthly series, peak dining hours (0–23 in local timezone), AOV, average bill value, order status counts, and revenue growth bps.
- **Dish & Category analytics (`dishes_service.py`):**
  - Best-selling, least-selling, category performance, paginated items (`limit`/`offset`), revenue share bps, prior-window trend delta, and rejected quantity tracked separately (excluded from revenue).
- **Table performance analytics (`tables_service.py`):**
  - Batched SQL across `RestaurantTable`, `Order`, `Bill`, and `QrVisitEvent`: orders/table, billed revenue, average bill, average dining duration, turnover/day (`turnover_per_day_x100`), QR visits, menu views, and visit-to-order conversion bps.
- **Portfolio analytics (`portfolio_service.py`):**
  - Multi-restaurant comparison strictly scoped to authenticated `OWNER` / `MANAGER` memberships using batched SQL (zero N+1, zero cross-tenant exposure). UI tab appears only when user manages >1 authorized restaurant.
- **Backward compatibility preserved:** Existing `GET /api/v1/restaurants/{id}/analytics/summary` and the default `Engagement` tab remain untouched.

---

## 2. Files Created & Modified

**Created:**
- `backend/app/services/analytics/timezone_utils.py`
- `backend/app/services/analytics/revenue_service.py`
- `backend/app/services/analytics/dishes_service.py`
- `backend/app/services/analytics/tables_service.py`
- `backend/app/services/analytics/portfolio_service.py`
- `backend/app/api/routers/analytics.py`
- `frontend/src/components/analytics/RevenueTab.tsx`
- `frontend/src/components/analytics/DishesTab.tsx`
- `frontend/src/components/analytics/TablesTab.tsx`
- `frontend/src/components/analytics/PortfolioTab.tsx`
- `tests/test_analytics_and_bi.py`
- `frontend/tests/analytics-and-bi-ui.spec.ts`

**Modified:**
- `alembic/versions/0012_analytics_ai_telemetry_and_bi.py` (adds `ix_orders_rest_created`, `ix_order_items_rest_created`, `ix_order_items_rest_item`)
- `backend/app/api/main.py` (registers `analytics.router`)
- `frontend/src/app/dashboard/analytics/page.tsx` (7-tab layout + `Custom` date range picker)
- `frontend/src/app/sw.ts` (`/analytics` as `NetworkOnly`)
- `frontend/src/lib/api-client.ts`, `frontend/openapi.json`, `frontend/src/lib/api-types.ts`

---

## 3. API Endpoints

- `GET /api/v1/restaurants/{restaurant_id}/analytics/revenue` (`MANAGER`+)
- `GET /api/v1/restaurants/{restaurant_id}/analytics/dishes` (`MANAGER`+)
- `GET /api/v1/restaurants/{restaurant_id}/analytics/tables` (`MANAGER`+)
- `GET /api/v1/analytics/portfolio` (`require_non_chef_user`, filtered to `OWNER`/`MANAGER` memberships)

---

## 4. Security & Verification

- `CHEF` receives HTTP `403` on `/analytics/revenue`, `/analytics/menu-engineering`, `/analytics/export`, and `/analytics/portfolio` (verified by `test_chef_role_blocked_on_analytics_bi_and_receipt_endpoints`).
- `frontend/tests/analytics-and-bi-ui.spec.ts` **passed** (all 7 tabs verified at `1440px` and `390px`, zero horizontal overflow); `analytics-revenue-1440.png` visually inspected.
- `frontend/tests/d6-analytics-settings.spec.ts`: **8/8 passed** (zero regression).
- **Pending external CI:** Live PostgreSQL query/RLS integration checks in `test_postgres_integration_analytics_rls_and_rbac` await CI Postgres 17.
