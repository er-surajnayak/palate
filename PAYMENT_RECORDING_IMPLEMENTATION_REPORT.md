# Payment Recording Implementation Report — Cash, UPI & Card (Offline)

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments` (branched off `origin/main` at `d188f7a`, PR #21 merged)
**Status:** Locally implemented and verified (not committed/pushed; hosted Supabase migration NOT executed).

---

## 1. Phase 0 Audit & Architecture Changes

- Confirmed PR #21 (`0007`–`0009`: `orders`, `order_items`, `order_submissions`, Kitchen Manager RBAC) is merged on `origin/main` (`d188f7a`).
- No prior billing/payment models, services, routers, or `/dashboard/billing` routes existed.
- Added an offline-first, gateway-agnostic billing & payment recording architecture using **exact integer minor units** (`paise` for INR) and **basis points** (`100 bps = 1%`) with **zero floating-point arithmetic**.
- Designed for future Cashfree/Razorpay/Stripe coexistence: `payment_records.method` and `status` allow online methods to coexist alongside `cash`, `upi_offline`, `card_pos`, and `other` without redesigning `bills` or `refund_records`.

---

## 2. Files Created & Modified

### Created
- `alembic/versions/0010_billing_and_payments.py`
- `backend/app/services/billing/__init__.py`
- `backend/app/services/billing/service.py`
- `backend/app/api/routers/billing.py`
- `frontend/src/components/billing/billing-utils.ts`
- `frontend/src/components/billing/RecordPaymentModal.tsx`
- `frontend/src/components/billing/BillDetailsModal.tsx`
- `frontend/src/components/billing/ReceiptModal.tsx`
- `frontend/src/app/dashboard/billing/page.tsx`
- `tests/test_billing_payments.py`
- `frontend/tests/billing-payments-ui.spec.ts`
- `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md`

### Modified
- `backend/app/db/models.py` (`RestaurantBillingConfig`, `Bill`, `PaymentRecord`, `RefundRecord`)
- `backend/app/api/main.py` (registered `billing.router` under `/api/v1`)
- `backend/app/api/routers/orders.py` (enriched `OwnerOrderResponse` ONLY with optional `bill_id`, `bill_number`, `bill_status`, `bill_grand_total_minor`, `bill_paid_minor`; `ChefOrderResponse` untouched)
- `frontend/openapi.json` & `frontend/src/lib/api-types.ts` (regenerated)
- `frontend/src/lib/api-client.ts` (added billing/payment/refund/receipt TypeScript interfaces)
- `frontend/src/components/ManagerShell.tsx` (moved `Billing` to active nav `/dashboard/billing`; hidden empty `Coming soon` section)
- `frontend/src/lib/navigation-boundary.ts` (added `'/dashboard/billing'` to `NON_CARBON_DASHBOARD_ROUTES`)
- `frontend/src/app/sw.ts` (added `/bills`, `/payments` to `NetworkOnly`)
- `frontend/src/components/CurrentOrdersPanel.tsx` (integrated `Generate Bill`, `Record Payment`, `Payment Details`, `Receipt` actions & bill status badges)
- `docs/DEVELOPMENT_LOG.md`

---

## 3. Database Migration Details (`0010_billing_and_payments.py`)

- `down_revision = "0009_order_session_auth"`
- **Tables added:**
  1. `restaurant_billing_configs` — 1:1 per restaurant (`legal_name`, `gstin`, `tax_inclusive`, `tax_components` JSONB, `service_charge_bps` CHECK `0..5000`, `invoice_prefix`, `receipt_header`, `receipt_footer`).
  2. `bills` — `restaurant_id`, `order_id`, `bill_number` (unique per restaurant), `status` (`draft | finalized | partially_paid | paid | void | refunded`), `currency`, minor-unit totals (`subtotal_minor`, `discount_minor`, `service_charge_minor`, `tax_total_minor`, `grand_total_minor`, `paid_minor`, `refunded_minor`), `tax_breakdown` JSONB, immutable frozen `receipt_snapshot` JSONB, `version`, audit metadata, partial unique active-bill index `uq_bills_active_order (WHERE status <> 'void')`, non-negative CHECK constraints.
  3. `payment_records` — `id`, `restaurant_id`, `bill_id`, `method` (`cash | upi_offline | card_pos | other`), `status` (`recorded | refunded | voided`), `amount_minor` (CHECK `> 0`), `reference_code`, `notes`, `client_request_id`, `recorded_by` (FK `user_profiles.id`), `recorded_by_email`, `recorded_at`, `updated_at`.
     - **DB-level tenant isolation:** composite FK `(restaurant_id, bill_id) → bills(restaurant_id, id) ON DELETE CASCADE` prevents referencing another restaurant's bill.
     - **Idempotency:** partial unique index `uq_payment_records_rest_req (WHERE client_request_id IS NOT NULL)`.
  4. `refund_records` — immutable audit records with composite FKs to `(restaurant_id, bill_id)` and `(restaurant_id, payment_record_id)`, CHECK `amount_minor > 0`, required `reason`, `actor_email`, and idempotency index `uq_refund_records_rest_req`.
- **RLS enabled** on all 4 tables via `ALTER TABLE ... ENABLE ROW LEVEL SECURITY;`.

---

## 4. API Endpoints & Schemas (`/api/v1`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| `GET` | `/restaurants/{id}/billing-config` | `MANAGER` / `OWNER` | Read tax & receipt config |
| `PATCH` | `/restaurants/{id}/billing-config` | `OWNER` | Update GST/tax/receipt settings |
| `POST` | `/restaurants/{id}/orders/{order_id}/bill` | `MANAGER` / `OWNER` | Generate finalized bill + frozen `receipt_snapshot` (returns existing active bill with `200` if already created) |
| `GET` | `/restaurants/{id}/bills` | `MANAGER` / `OWNER` | List bills & real KPI summary (`status`, `method`, `date_from`, `date_to`) |
| `GET` | `/restaurants/{id}/bills/{bill_id}` | `MANAGER` / `OWNER` | Read bill detail, payment history, and refunds |
| `POST` | `/restaurants/{id}/bills/{bill_id}/payments` | `MANAGER` / `OWNER` | Record offline Cash/UPI/Card/Other payment (`Idempotency-Key` or `client_request_id`) |
| `POST` | `/restaurants/{id}/bills/{bill_id}/refunds` | `MANAGER` / `OWNER` | Record partial/full refund preserving original `PaymentRecord` |
| `POST` | `/restaurants/{id}/bills/{bill_id}/void` | `MANAGER` / `OWNER` | Void unpaid bill only (`409` if recorded payments exist) |

`OwnerOrderResponse` optionally includes `bill_id`, `bill_number`, `bill_status`, `bill_grand_total_minor`, and `bill_paid_minor`. `ChefOrderResponse` contains **zero** billing or financial fields.

---

## 5. Frontend Functionality Implemented (Zero `@carbon`)

- **Modern Gastronomy only** (`ManagerShell`, Fraunces + Manrope, Lucide icons, Porcelain/Espresso/Paprika/Oat/Herb palette, zero `@carbon/*` imports).
- **`CurrentOrdersPanel.tsx`:** Inline bill status pill + `Generate Bill`, `Record Payment`, `Payment Details`, `Receipt` actions (gated on `canManageMenus`).
- **`RecordPaymentModal.tsx`:** Bill summary, selectable Cash / UPI / Card cards, honest manual-verification notice for UPI/Card (never claims auto-verification), outstanding default + quick-fill button, string-based exact integer paise parser (`parseCurrencyToMinor`), two-step confirmation review screen showing remaining balance after payment, stable `client_request_id`, and synchronous `inFlightRef` lock preventing double-click duplicates.
- **`BillDetailsModal.tsx`:** Full totals strip (`Total bill`, `Total received`, `Outstanding`), split-tender Payment History table (`Method`, `Amount`, `Reference`, `Recorded by`, `Date & time`, `Status`, `Refund` action), inline Refund form, and Refund History list.
- **`ReceiptModal.tsx`:** Renders immutable `receipt_snapshot` (restaurant legal name, GSTIN, items, subtotal, discount, service charge, tax breakdown, grand total) + live split-tender payment & refund breakdown + `window.print()` stylesheet.
- **`/dashboard/billing`:** `Bills & Transactions` tab (KPI cards, Cash/UPI/Card totals, `Today / Yesterday / Last 7 days / Last 30 days / Custom` presets, method & status filters, honest empty state) and `Billing Settings` tab (Owner write, Manager read-only, `Preset: GST 5%` helper).

---

## 6. Security & RLS

- `CHEF` (Kitchen Manager) accounts receive **HTTP 403** on every billing/payment/refund/receipt endpoint and never see bill fields in `/chef/*` APIs.
- `STAFF` accounts receive **HTTP 403** on billing/payment endpoints.
- `MANAGER` can view/bill/pay/refund but receives **HTTP 403** on `PATCH /billing-config` (`OWNER` only).
- Cross-restaurant access blocked at both FastAPI RBAC (`require_restaurant_role`) and PostgreSQL composite FK `(restaurant_id, bill_id)` / RLS layers.
- Concurrent payment submissions serialized via `pg_advisory_xact_lock` + `SELECT ... FOR UPDATE`, preventing accidental overpayment.
- Every mutation (`billing_config_updated`, `bill_generated`, `payment_recorded`, `payment_refunded`, `bill_voided`) is recorded in `AuditLog`. Financial records are never deleted.

---

## 7. Actual Verification & Test Results

### Backend (`pytest`)
- `.\.venv\Scripts\pytest.exe -v tests/test_billing_payments.py tests/test_chef_orders_kds.py tests/test_audio_stt.py tests/test_menu_schema.py tests/test_auth_google_ready.py -k "not postgres_integration"`
  - **51 passed, 6 deselected (Postgres integration), 0 failed** (1 pre-existing `fitz` deprecation warning).
- Note: Local PostgreSQL (`127.0.0.1:5432`) and Docker Desktop were offline in this environment; the 3 new PostgreSQL integration tests in `tests/test_billing_payments.py` (`test_postgres_integration_rls_enabled_on_billing_tables`, `test_postgres_integration_payments_split_tender_refunds_rbac_and_isolation`, `test_postgres_integration_concurrent_payments_never_overpay`) are written and ready to run in CI Postgres 17.

### Frontend Checks
- Carbon import audit (`git diff origin/main -- frontend/src | Select-String "@carbon"`): **0 hits**
- `node --test staging-gateway.test.mjs`: **2/2 passed**
- `npx tsc --noEmit`: **passed (0 errors)**
- `npm run lint`: **passed (0 errors, 0 warnings)**
- `npm run build`: **passed (26/26 routes, including `/dashboard/billing`)**

### Playwright UI & Regression Tests
- `billing-payments-ui.spec.ts`: **1/1 passed** (covers Generate Bill, Cash/UPI/Card split tender ₹300 + ₹500 + ₹200 = ₹1000, validation error, simulated 409 API error handling, double-click submit idempotency verifying exactly 3 POSTs total, Payment History table, Receipt immutability & GSTIN, Billing dashboard KPIs/empty state, zero `@carbon`, zero overflow at 1440 & 390).
- Regression run (`d6-analytics-settings`, `d8-guest-design`, `orders-kitchen-manager-ui`): **10/10 passed**.
- **Screenshots visually inspected (`frontend/test-results/billing-screenshots/`):**
  - `orders-panel-billing-1440.png`
  - `record-payment-upi-1440.png`
  - `payment-confirm-1440.png`
  - `payment-history-split-1440.png` *(widened `BillDetailsModal` from `max-w-2xl` to `max-w-4xl` after first visual review caught right-edge clipping on the `Recorded` badge)*
  - `receipt-modal-1440.png`
  - `billing-dashboard-1440.png`
  - `billing-dashboard-390.png`

---

## 8. Known Limitations

- **Offline / manual only:** No Cashfree, Razorpay, Stripe, UPI intent/QR payment collection, webhook verification, PCI card handling, or automated bank reconciliation.
- **INR formatting:** Reuses existing `formatMinorUnits()` in `frontend/src/lib/customer/pricing.ts` (`₹1000` without Indian thousands comma) to avoid modifying shared pricing modules unnecessarily.
- **Date presets in UTC:** `date_from`/`date_to` filter presets use UTC ISO dates; timezone-localized day boundaries can be added alongside Slice 2 Analytics.
- **Local Postgres unavailable:** Full DB integration tests (`test_postgres_integration_*`) will execute on GitHub Actions CI once pushed/PR'd.

---

## 9. Manual Deployment & Migration Steps

1. Review and approve commit/push/PR for `feat/billing-offline-payments`.
2. Let CI (`backend-and-frontend` with Postgres 17 + `cloudflare-build`) execute migration `0010_billing_and_payments` and all integration/E2E tests.
3. Coordinate hosted Supabase migration via `make cloud-migrate` (which also runs `scripts/configure_supabase_rls.py`) **before** deploying `main` to Render staging (`scripts/start_staging.py` fails closed on migration head mismatch).
4. **Do NOT apply hosted migrations unilaterally.**
