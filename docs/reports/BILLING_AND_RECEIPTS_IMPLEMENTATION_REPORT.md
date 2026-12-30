# Billing & Professional Receipt Generation — Implementation Report

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments` (off `origin/main` `d188f7a`)
**Payment Status:** **ON HOLD** — Existing offline payment implementation (`0010`, `PaymentRecord`, `RefundRecord`, `RecordPaymentModal`, `BillDetailsModal`, `PAYMENT_RECORDING_IMPLEMENTATION_REPORT.md`) preserved completely unchanged. No new payment methods, gateways, webhooks, or online payment flows were added.

---

## 1. Features Implemented

- **Extended restaurant billing configuration (`0011_billing_receipts_and_splits.py`):**
  - `state`, `pin_code`, `tagline`, `show_gstin`, `rounding_mode` (`none | nearest_rupee | floor_rupee | ceil_rupee`), `paper_width_mm` (`58 | 80 | 210`), `kot_header`, `receipt_terms`, `receipt_return_message`, and `show_receipt_qr`.
  - Preserves India GST defaults (`CGST` / `SGST`), custom tax components, tax-inclusive / tax-exclusive modes, service charge in basis points, invoice prefix, receipt header/footer, and `OWNER`-only write protection.
- **Draft, refresh, finalize, discount, rounding, and split billing:**
  - Flat and percentage (`discount_bps`) discounts with reason.
  - Pure integer minor-unit round-off (`nearest_rupee`, `floor_rupee`, `ceil_rupee`, `none`).
  - Draft bill workflow (`as_draft=True`, `POST /refresh`, `POST /finalize`) locking an immutable `receipt_snapshot` upon finalization.
  - Informational bill splitting (`POST /split`): `equal` (exact integer division with remainder paise on first shares) and `by_item` (proportional tax/discount/service/round-off allocation summing strictly to `grand_total_minor`). No payment rows created.
- **Deterministic POS-style receipt generation (`backend/app/services/receipts/`):**
  - `receipt_schema.py`, `receipt_service.py`, `receipt_renderer.py`, `receipt_pdf.py`.
  - Zero AI calls, zero external PDF APIs; uses already-installed `pymupdf` (`import pymupdf`) and `segno`.
  - Centered restaurant branding (optional logo, legal name, tagline, address/city/state/PIN, phone, GSTIN if enabled, header), transaction metadata (Bill #, Order #, restaurant-local Date/Time via `ZoneInfo`, Table, Guest, Cashier), wrapped `ITEM / QTY / AMOUNT` table with modifiers & notes, financial summary (Subtotal, Discount + reason, Service Charge, CGST/SGST/other taxes, Round-off, Grand Total), optional payment section **only when reliable existing `payment_records` exist** (otherwise displays honest `Status: Bill Finalized`), optional split summary, configurable footer/return-visit/terms/website, and optional genuine menu QR (`{origin}/m/{slug}`, never fake payment QR).
  - PDF currency uses ASCII-safe `Rs.` for INR so zero missing-glyph boxes (`□`) render on Windows or Linux viewers.
- **Guest read-only receipt access:**
  - `GET /api/v1/public/restaurants/{slug}/orders/{order_id}/receipt` and `/receipt.pdf` protected by existing `X-Palate-Order-Session` token validation, returning `Cache-Control: no-store` and `Referrer-Policy: no-referrer`.
  - `ShortlistSheet.tsx` shows a `Receipt PDF` button on active guest orders once a finalized non-void bill exists.

---

## 2. Files Created & Modified

**Created:**
- `alembic/versions/0011_billing_receipts_and_splits.py`
- `backend/app/services/receipts/__init__.py`
- `backend/app/services/receipts/receipt_schema.py`
- `backend/app/services/receipts/receipt_service.py`
- `backend/app/services/receipts/receipt_renderer.py`
- `backend/app/services/receipts/receipt_pdf.py`
- `frontend/src/components/billing/GenerateBillModal.tsx`
- `frontend/src/components/billing/SplitBillModal.tsx`
- `tests/test_receipts_and_kot.py`
- `frontend/tests/receipts-and-kot-ui.spec.ts`

**Modified:**
- `backend/app/db/models.py` (new columns on `RestaurantBillingConfig` & `Bill` only)
- `backend/app/services/billing/service.py` & `__init__.py`
- `backend/app/api/routers/billing.py`
- `backend/app/api/routers/orders.py` (attaches bill summary to active guest order when finalized non-void bill exists)
- `frontend/src/lib/api-client.ts`, `frontend/openapi.json`, `frontend/src/lib/api-types.ts`
- `frontend/src/components/billing/billing-utils.ts` (`formatReceiptMinor`, `Draft` badge)
- `frontend/src/components/billing/ReceiptModal.tsx`
- `frontend/src/components/CurrentOrdersPanel.tsx` (`Options` modal trigger, `SplitBillModal`, `restaurantId` on `ReceiptModal`)
- `frontend/src/app/dashboard/billing/page.tsx` (`Receipt & KOT Templates` tab, `Split` button, mobile horizontal scroll on tablist)
- `frontend/src/components/customer/ShortlistSheet.tsx` & `frontend/src/app/m/[slug]/page.tsx`

---

## 3. Database Migration

- `0011_billing_receipts_and_splits` (`down_revision = "0010_billing_and_payments"`).
- Adds backward-compatible columns with server defaults and CHECK constraints (`ck_billing_config_rounding_mode`, `ck_billing_config_paper_width`, `ck_bills_discount_type`, `ck_bills_discount_bps_range`).
- **Hosted Supabase migration NOT executed** (coordinated externally via `make cloud-migrate`).

---

## 4. API Endpoints Added

- `POST /api/v1/restaurants/{restaurant_id}/bills/{bill_id}/refresh` (`MANAGER`+)
- `POST /api/v1/restaurants/{restaurant_id}/bills/{bill_id}/finalize` (`MANAGER`+)
- `POST /api/v1/restaurants/{restaurant_id}/bills/{bill_id}/split` (`MANAGER`+)
- `GET /api/v1/restaurants/{restaurant_id}/bills/{bill_id}/receipt` (`MANAGER`+)
- `GET /api/v1/restaurants/{restaurant_id}/bills/{bill_id}/receipt.pdf?paper=a4|80mm|58mm` (`MANAGER`+)
- `GET /api/v1/public/restaurants/{slug}/orders/{order_id}/receipt` (`X-Palate-Order-Session`)
- `GET /api/v1/public/restaurants/{slug}/orders/{order_id}/receipt.pdf?paper=a4|80mm|58mm` (`X-Palate-Order-Session`)

---

## 5. Verification & Screenshots

- `tests/test_receipts_and_kot.py` (non-DB): **9/9 passed** (formatting, percent discount, rounding, equal/by-item splits, A4/80mm/58mm PDF & HTML without payments, missing GSTIN/customer, existing payments, invalid logo graceful skip).
- `tests/test_analytics_and_bi.py::test_chef_role_blocked_on_analytics_bi_and_receipt_endpoints`: **passed** (CHEF receives HTTP `403` on `/receipt.pdf`).
- `frontend/tests/receipts-and-kot-ui.spec.ts`: **2/2 passed** (`pos-receipt-80mm-1440.png`, `pos-receipt-a4-1440.png`, `billing-templates-1440.png`, `kot-80mm-1440.png` visually inspected).
- `frontend/tests/billing-payments-ui.spec.ts`: **passed** (existing offline payment recording preserved; receipt assertion updated to exact `₹1,000.00`).
- **Pending external CI:** `test_postgres_integration_receipt_snapshot_immutability_and_guest_auth` awaits CI Postgres 17 (local Postgres offline).
