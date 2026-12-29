# Slice D research/spec notes — R148, R151, R152, R153

Status: research/spec only, 2026-12-29. No gateway, white-label, POS, or
public API/webhook build code in this slice.

## R148 — Recurring subscription payments

- Cashfree remains on hold; do not add gateway SDKs, checkout, mandates, or
  webhook handlers until Suraj reopens the decision.
- Current implementation is manual/offline subscription invoices and payment
  recording, distinct from guest-order bills.
- Future design must decide: provider, mandate/UPI Autopay/card support,
  retry/dunning, grace period, trial conversion, proration on upgrade/
  downgrade, refunds, GST/tax invoice rules, commission collection, payment
  failure state transitions, idempotent webhook processing, reconciliation,
  and provider-secret handling through approved secure flows only.
- Reuse subscription invoice/payment ledger as the internal source of truth;
  gateway events should allocate to invoices, never mutate guest bills.

## R151 — Custom branding and white-label support

- Research only. Existing restaurant branding fields/logo/cover and receipt
  templates are the starting point; do not create a parallel branding system.
- Future spec must define entitlement gating, guest menu branding, Manager
  branding, receipt/KOT branding, custom domain/SSL ownership, email sender
  identity, asset validation, fallback to `palate.` branding, and removal on
  downgrade without deleting restaurant assets.
- Canonical Figma access is still needed before visual implementation.

## R152 — POS integrations

- Research only. Existing live billing/POS receipts, offline Cash/UPI/Card
  recording, refunds, KOT, and analytics are the duplicate-check baseline.
- Future spec must name target POS vendors, sync direction, menu/order/bill/
  payment ownership, offline conflict rules, tax/receipt authority, credential
  storage, rate limits, and reconciliation reports. Do not build a second
  billing stack.

## R153 — External API and webhook integrations

- Research only. Existing FastAPI/OpenAPI is internal product API, not a
  public developer platform.
- Future spec must define API keys/OAuth, scopes, tenant isolation, versioning,
  rate limits, idempotency, webhook signing/replay, event catalogue, delivery
  retries/dead-letter handling, audit logs, and developer documentation.
- Subscription entitlement checks must be server-side and config-driven.

## Decisions for Suraj/Tara

- Pricing/caps/add-on prices and trial-expiry behaviour.
- Unlimited customer AI search vs capped AI usage/credits.
- Commission base, tax treatment, invoice numbering/legal format, refunds.
- Manager/staff subscription visibility.
- Platform-admin manual activation ownership and audit review.
- Whether plan-held tables block guest QR ordering or only Manager activation.
