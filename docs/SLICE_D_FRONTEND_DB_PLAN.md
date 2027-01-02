# Slice D — Frontend surfaces, design rules, and DB plan

Status: planning note, 2026-12-29. Based on local `main` `fe22eb2` plus the
Slice D entitlement foundation. The owner's PC copy also includes PR #27
reset-password; that does not change the subscription surfaces below.

## Where subscription changes should be visible

### Primary surface: new `/dashboard/subscription`

Add a Manager navigation item **Subscription** after Billing and before
Settings. This is the main testable home for Slice D.

Suggested tabs/sections:

- **Overview:** current plan (Starter/Professional/Enterprise), trial state
  and trial end date, billing period, table/outlet usage against configured
  allowance, active add-ons, next invoice/status, excess warnings.
- **Plan & add-ons (R147/R150):** compare configured plans without invented
  prices, preview upgrade/downgrade, show gained/lost features, show excess
  tables/outlets, let the owner choose resolution, request/activate manual
  add-ons.
- **Invoices (R149):** subscription invoices only, clearly separated from
  guest-order bills. Manual/offline payment status, download/print invoice,
  payment reference/notes where permitted.
- **Usage (R154 context):** tables, outlets, AI usage if capped, commission
  summary if approved. Do not build capped-AI UI until the unlimited vs
  capped decision is made.

Owner-only for plan changes, add-on activation, and invoice payment actions.
Manager/staff visibility needs Suraj/Tara confirmation; Kitchen Manager
(`/chef`) must not see subscription/billing management.

### Existing surfaces that must reflect entitlements

- **Overview `/dashboard`:** compact plan/trial card and urgent excess or
  past-due alert linking to `/dashboard/subscription`.
- **Billing `/dashboard/billing`:** keep guest bills, POS receipts, refunds,
  and receipt templates here. Add a clear link/tab to subscription invoices;
  do not mix subscription invoices into guest bill transactions.
- **Tables & QR `/dashboard/tables` and `/dashboard/qr`:** usage meter
  (used / included + add-ons), add-table entitlement check, downgrade excess
  selection, and clear inactive/plan-held state for excess QR tables. Excess
  tables are never silently deleted or archived.
- **Onboarding `/dashboard/onboarding`:** trial/plan allowance while creating
  initial tables; explain extra-table add-on path without invented pricing.
- **Settings `/dashboard/settings`:** owner-only subscription summary/link;
  later white-label controls (R151, spec only this round).
- **Analytics `/dashboard/analytics`:** entitlement-gated analytics tiers and
  usage dashboard entry points; locked states must explain the required plan
  without hard-coded prices.
- **Restaurants `/dashboard/restaurants`:** outlet count/allowance when
  multi-outlet limits apply.
- **Guest menu `/m/[slug]`:** no subscription management UI. Only downstream
  effects such as white-label branding (later) or a plan-held table QR state.

### Manual/admin activation

There is no existing internal admin UI in the dashboard. R150 manual
activation therefore needs one of:

1. an owner-facing request flow plus Tara/Suraj-side manual activation, or
2. a later internal admin surface with explicit platform-admin authorization.

Do not expose manual activation to restaurant owners as self-serve payment
until pricing, payment, and approval rules are decided.

## Design system rules to follow

Modern Gastronomy, zero Carbon on redesigned Manager routes.

- Register `/dashboard/subscription` in
  `frontend/src/lib/navigation-boundary.ts` non-Carbon routes and use
  `ManagerShell` + `BoundaryLink` patterns.
- Fonts: Fraunces for display headings (`font-display`), Manrope for UI/body
  (`font-sans`). Brand remains lowercase `palate.`
- Tokens from `frontend/src/styles/tokens.css`:
  porcelain `#faf7f2`, surface `#fffdf9`, espresso `#241c18`,
  paprika `#a83f28`, paprika-dark `#8c3421`, oat `#eaddd0`,
  herb `#536b50`, border `#e3d5c6`, text-muted `#6f6259`,
  marigold `#f2a93b`.
- Marigold is reserved for Ask Palate / AI / voice. Do not use it as the
  subscription CTA or generic highlight colour.
- Primary actions: paprika pill buttons; secondary actions: porcelain/oat
  bordered pills. Cards: surface/porcelain, `border-border`, rounded-2xl/3xl.
- Headings follow Billing/Analytics pattern: small uppercase paprika eyebrow,
  Fraunces `text-3xl sm:text-4xl` title, muted supporting copy.
- Inputs follow Billing pattern: min-height 44px, rounded-xl, porcelain
  background, border token, paprika focus ring.
- Use Lucide icons already in the project; no emoji UI icons.
- Money/usage numbers use tabular numerals. Pricing shows “Pricing to be
  confirmed” or configured values only; never invent prices.
- Accessibility: visible focus, labels for every control, `aria-current` nav,
  status text not colour alone, mobile layout checked at small widths.
- Test with Playwright fixtures/screenshots for owner, manager/staff denial,
  trial, upgrade, downgrade excess, add-on coverage, invoice states, and
  mobile. Test site changes on pinned staging after Tara/Suraj deploy gate.

## DB schema changes needed

No subscription tables exist yet. Existing reusable tables include
`restaurants`, `restaurant_memberships`, `restaurant_tables`, `audit_logs`,
`restaurant_billing_configs`, `bills`, `payment_records`, and
`refund_records`. Guest `bills` must not be reused as subscription invoices.

Implemented migration `0017_slice_d_lifecycle` (sequenced after PR #49 `0015` ledger and PR #53 `0016` service requests; `down_revision` placeholder on `0014_direct_upi_payments` until Tara confirms the 0016 revision id at the gate — do not host-run as-is) (UPI) / A1 `0013_subscriptions_entitlements`:

1. **A1 `account_subscriptions` + entitlement config/resolver/overrides/events (reused, not duplicated)**
   Versioned, config-driven plan matrix: `plan_code`
   (`starter|professional|enterprise`), `version`, effective dates,
   `included_tables`, `included_outlets`, `features` JSONB,
   `commission_bps`, nullable `price_minor`/`currency` until pricing is set,
   `is_active`. No Free plan row.
2. **Slice D lifecycle tables referencing `account_subscriptions.id`**
   One current subscription per restaurant: `restaurant_id`, `plan_code`,
   `state` (`trial|active|past_due|cancelled`), trial start/end, current
   period start/end, entitlement config version/snapshot, cancellation
   fields, timestamps. Partial unique index for one non-cancelled/current
   subscription per restaurant.
3. **`subscription_plan_changes`**
   Audit/scheduling record: from/to plan, requested/effective dates, status
   (`previewed|scheduled|applied|cancelled|blocked_excess`), excess snapshot
   JSONB, owner resolution JSONB, actor, idempotency key.
4. **`subscription_add_on_catalog`** and
   **`restaurant_subscription_add_ons`**
   Catalog code/name/entitlement deltas; restaurant activation quantity,
   status, start/end, manual activation actor/reason, idempotency key.
   Distinct naming from menu-item add-ons.
5. **`subscription_invoices`** and
   **`subscription_invoice_line_items`**
   Invoice number, restaurant/subscription FKs, period, status
   (`draft|issued|partially_paid|paid|void|overdue`), currency, subtotal/tax/
   total/paid minor units, tax snapshot, issued/due/paid/void timestamps,
   immutable snapshot JSONB. Reuse receipt/PDF rendering primitives where
   suitable, not guest bill rows.
6. **`subscription_invoice_payments`**
   Manual/offline payments: method, amount minor, reference, notes, actor,
   recorded/voided timestamps, idempotency key. Distinct from guest
   `payment_records`, or a carefully reviewed shared payment abstraction if
   Tara prefers.
7. **Table excess state**
   Prefer a reversible plan-hold marker over deletion/archive. Options:
   `restaurant_tables.plan_hold_at`/`plan_hold_reason`, or a separate
   `table_entitlement_states` table. Needs Tara decision because it affects
   QR/public ordering behaviour.
8. **Usage metering (only if AI caps are approved)**
   `subscription_usage_events` or counters for AI credits/overage. Skip until
   unlimited vs capped AI search is resolved.
9. **Security/tenant isolation**
   Composite tenant FKs where practical, check constraints for plan/state/
   amounts, indexes by restaurant/status/period, enable RLS on new tables to
   match existing Supabase pattern, and audit sensitive changes in
   `audit_logs`.

## What we can do with current access

- Work locally in the clone/branch: backend domain code, models, Alembic
  migration file, API routes/schemas, frontend pages/components, tests,
  Playwright fixtures/screenshots, docs/development log.
- Read GitHub repo, Master Feature Register, subscription sheet, staging.
- Edit files in the owner's PC project with approval prompts, and sync changed
  files there. No shell/Git/test runner is available on the PC through Muse.
- Prepare PR-ready diff/report for Tara: slice/IDs, branch/PR, files, tests,
  screenshots, DB/migration, duplicate check, blockers/decisions.

## What Tara/Suraj must do or gate

- Suraj decisions: pricing, caps, extra-table pricing, trial-expiry rules,
  commission/tax/invoice legal rules, unlimited vs capped AI, manager/staff
  visibility, table plan-hold behaviour.
- Tara verification and merge after Suraj's gate.
- Hosted Supabase migration: coordinated run only, with Tara verification and
  Suraj approval; Render schema-head sequencing and deploy/live-check.
- Production/staging seed or activation of entitlement configs and any manual
  subscription/add-on activation requiring platform-admin access.
- Supabase/Render/Cloudflare configuration, secrets, Cashfree or any payment
  gateway, and canonical Figma file access.
- No merge, deploy, or hosted migration by Aakarsh/Albus.
