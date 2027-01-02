# Slice D — Subscription lifecycle spec

Status: local PR-ready implementation in progress 2026-12-29 on
`slice-d-subscription-lifecycle`, based on `origin/main` `0a27aa5` (PR #27;
PR #22 billing/receipts live). Not committed/pushed/PR'd. No merge, deploy,
or hosted migration without Tara's verification and Suraj's gate.

## Scope

Team 8, Master Feature Register R143-R155 (all Proposed). Active this round:

- R147 subscription upgrades/downgrades, including reversible excess handling.
- R149 subscription invoices, manual/offline first.
- R150 paid add-ons: data model/spec plus manual activation/admin flow.
- R148 recurring payments: design only; Cashfree on hold, no gateway code.
- R151 white-label, R152 POS, R153 API/webhooks: research/spec only.

Context features: R143 plans, R144 limits, R145 entitlements, R146 AI usage
limits/credits, R154 usage dashboard, R155 support/help center.

## Confirmed rules

- Plans are Starter, Professional, and Enterprise only. There is no Free
  plan. A Starter-level trial is a trial state, not a plan. Suraj confirmed a 30-day Starter-level trial; A1 config/settings/env default to 30 and UI/API read configured duration.
- Pricing is TBD by Suraj. Never invent prices; proposal-sheet prices are not
  final.
- Entitlements are config-driven. Do not hard-code plan limits through the
  codebase.
- Downgrade excess must be explicit and reversible. Nothing is silently
  deleted.
- Check duplicate/overlap before building. Improve existing implementations
  rather than building twice, especially kitchen/orders and billing.
- Test site changes on the pinned staging link.

## Duplicate check at foundation start

- Kitchen/orders: PR #21 is merged and live on staging. Do not rebuild it.
- Billing/receipts: PR #22 is present on local `main` at `fe22eb2`
  (2026-12-29). R149 must reuse/improve the existing billing and receipt
  services (`backend/app/services/billing/`, `backend/app/services/receipts/`,
  `backend/app/api/routers/billing.py`) rather than creating a second
  invoicing stack. Subscription invoices still need a distinct lifecycle and
  audit model from guest-order bills/receipts.
- Tables/QR: R147 touches existing `RestaurantTable` records. Excess tables
  should be reported for owner resolution, not deleted or archived silently.
- Menu-item add-ons already exist for dishes. R150 paid subscription add-ons
  are a different concept and must use distinct naming in APIs and UI.

## Implemented locally

- `backend/app/services/subscriptions/entitlements.py`
  - Paid plan codes only; `free` is rejected with guidance to use trial state.
  - Config-supplied plan entitlements and manually activated add-on quantities.
  - Pure plan-change preview for tables/outlets and gained/lost features.
  - Excess resource IDs are reported in caller order for owner resolution.
- DB models + Alembic migration `0017_slice_d_lifecycle` (sequenced after PR #49 `0015` ledger and PR #53 `0016` service requests; `down_revision` placeholder on `0014_direct_upi_payments` until Tara confirms the 0016 revision id at the gate — do not host-run as-is) (UPI) / A1 `0013_subscriptions_entitlements`, reusing A1 account subscriptions/config/resolver/overrides/events for
  restaurant subscriptions, plan changes, add-on catalog/activations,
  subscription invoices/line items/manual payments, RLS enablement, tenant
  FKs/constraints/indexes, and reversible `restaurant_tables.plan_hold_*`.
- Owner-only subscription APIs for overview/trial, plan preview, plan-change
  create/apply/cancel, add-on request/cancel, platform-admin manual add-on
  activation/rejection, and manual invoice create/list/detail/payment/void.
  R149 reuses live billing payment-method/outstanding validation; subscription
  invoices remain distinct from guest `bills`.
- Frontend `/dashboard/subscription` plus dashboard/Tables/Billing/Settings
  reflections, Modern Gastronomy zero-Carbon.
- `docs/SLICE_D_RESEARCH_NOTES.md` for R148/R151/R152/R153 research/spec only.
- `tests/test_subscription_lifecycle.py` and Playwright subscription UI tests.
  Test caps/amounts are fixtures only, not production limits or pricing.

## Next gates

1. Aakarsh frontend verification and approval.
2. Commit/push/PR only after that approval.
3. Tara verification; Suraj gate for merge/deploy/hosted migration.
4. Seed add-on catalog and confirm A1 entitlement/pricing config with Suraj-approved caps/pricing
   before production use; nullable pricing remains TBD until then.

## Decisions still needed

- Final pricing, included table/outlet caps, and extra-resource pricing.
- Whether customer AI search is unlimited (Master Subscription Draft) or
  capped with overage packs (some proposal tabs).
- Trial length confirmation in product copy and entitlement behaviour at
  trial expiry.
- Commission collection mechanics, tax treatment, refunds, and invoice
  numbering/legal requirements.
- Canonical Figma file access for design work.
