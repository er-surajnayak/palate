# Thermal Printing & KOT — Implementation Report

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments`

---

## 1. Features Implemented

- **Deterministic HTML/CSS & PDF printing (`80mm`, `58mm`, `A4`):**
  - Dedicated print stylesheet [print.css](file:///e:/palate-person4/frontend/src/styles/print.css) imported in [layout.tsx](file:///e:/palate-person4/frontend/src/app/layout.tsx).
  - Hides dashboard sidebar, headers, modal chrome, buttons, overlays, and toasts during `@media print`; renders strictly `[data-print-surface="true"]` sized for `80mm` (`76mm` safe width), `58mm` (`54mm` safe width), or `a4` (`180mm`).
  - Zero paid printing services or external conversion APIs.
- **Strictly price-free Kitchen Order Tickets (KOT):**
  - `KotDocument` & `KotLineItem` Pydantic schemas contain **zero** price, total, currency, tax, discount, or payment fields.
  - Excludes rejected items by default; preserves table number, order number, local date/time, item quantities, variants, add-ons, combos, per-item specifications, and order notes.
  - Server-side PDF endpoints using PyMuPDF:
    - `GET /api/v1/chef/restaurants/{restaurant_id}/orders/{order_id}/kot.pdf?paper=80mm|58mm` (Kitchen Manager scoped)
    - `GET /api/v1/restaurants/{restaurant_id}/orders/{order_id}/kot.pdf?paper=80mm|58mm` (`MANAGER`+)
- **Reusable KOT Print Modal (`KotPrintModal.tsx`):**
  - `80mm | 58mm` switcher, browser print fallback (`window.print()`), and direct PDF download.
  - Wired into both `/chef` KDS (`KitchenOrderCard.tsx` + `chef/page.tsx`) and Manager `CurrentOrdersPanel.tsx`.
- **Receipt & KOT Templates Tab:**
  - Added to `/dashboard/billing` with live POS Receipt (`80mm/58mm/A4`) and price-free KOT previews.

---

## 2. Files Created & Modified

- **Created:** `frontend/src/styles/print.css`, `frontend/src/components/kitchen/KotPrintModal.tsx`, `backend/app/services/receipts/receipt_renderer.py`, `backend/app/services/receipts/receipt_pdf.py`.
- **Modified:** `frontend/src/app/layout.tsx`, `frontend/src/app/chef/KitchenOrderCard.tsx`, `frontend/src/app/chef/page.tsx`, `frontend/src/components/CurrentOrdersPanel.tsx`, `frontend/src/app/dashboard/billing/page.tsx`, `backend/app/api/routers/orders.py`, `frontend/src/app/sw.ts` (`/kot`, `/receipt` as `NetworkOnly`).

---

## 3. Verification

- `tests/test_receipts_and_kot.py::test_kot_pdf_and_html_are_strictly_price_free[80mm]` & `[58mm]`: **passed** (verified zero prices, rejected item excluded, clean wrapped text).
- `frontend/tests/receipts-and-kot-ui.spec.ts` (`Kitchen Order Ticket modal is strictly price-free on /chef KDS`): **passed**; screenshot `frontend/test-results/v1-screenshots/kot-80mm-1440.png` visually inspected.
- Regression: `frontend/tests/orders-kitchen-manager-ui.spec.ts` **passed**.

---

## 4. Known Limitations

- Browser printing (`window.print()`) + downloadable PDF are prioritized for cross-device reliability; direct WebUSB/ESC-POS raw hardware printing is deferred until specific printer hardware models are chosen.
