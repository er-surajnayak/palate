# Operator Subscription Endpoints — Spec (NOT built; decision needed from Suraj)

Status: **plan/spec only, 2027-01-01 (Slice A2.1)**. No operator/admin
endpoints are implemented in this slice, and no admin auth mechanism was
invented. This document records what is missing, why, and the decisions
Suraj must make before anyone builds it.

## Current state (verified in code on `main` d893eac)

- Plans are Starter / Professional / Enterprise only. **No Free plan.**
  Pricing is TBD (not invented anywhere). New owners get a 30-day
  Starter-level trial (`trialing`); expiry is resolved lazily by the A2
  resolver (`trial_expired`), with no cron sweeper.
- A restaurant owner **cannot self-reactivate** an expired, canceled
  (past its access period), or suspended subscription:
  `PATCH /api/v1/subscription/plan` returns
  `403 ACTIVATION_REQUIRES_OPERATOR`
  (`change_subscription_plan` in
  `backend/app/services/subscriptions/service.py`).
- There is **no platform-admin/operator auth mechanism in the codebase**:
  no admin role, no `is_admin` flag, no operator token. Existing auth is
  owner/staff/manager/chef restaurant RBAC plus dev auth (local only).
  Restaurant OWNER is a tenant role, not a Palate operator role, and must
  never be treated as one.
- Service-layer primitives an operator flow would reuse already exist and
  are audited via `SubscriptionEvent`: `set_entitlement_override`
  (per-subscription feature/quota overrides), `change_subscription_plan`
  (idempotency + optimistic version + downgrade guard), and the pure
  resolver in `backend/app/services/subscriptions/resolver.py`.
- Since Slice A2.1, an expired/read-only subscription also blocks guest
  ordering and billing writes (403 `TRIAL_EXPIRED` /
  `SUBSCRIPTION_SUSPENDED` / `SUBSCRIPTION_CANCELED`), while reads,
  export, and the guest menu stay available. That makes the missing
  reactivation path user-visible: an expired restaurant currently has
  **no in-product way back** until an operator acts out-of-band
  (direct DB edit), which is not audited.

## Proposed operator surface (to build only after Suraj's decisions below)

All under `/api/v1/admin/subscriptions/*`, operator-auth only, every
mutation requiring a non-empty `reason`, an idempotency key, and writing
a `SubscriptionEvent` with the operator identity:

1. `GET /admin/subscriptions/{id}` — status, plan, trial/period/grace
   dates, overrides, recent events (no owner PII beyond what support
   needs; exact field set TBD by Suraj).
2. `POST /admin/subscriptions/{id}/reactivate` — expired/canceled/
   suspended → `active` (or a fresh trial, only if Suraj approves trial
   resets) with explicit plan + period end supplied by the operator;
   no pricing is computed or invented server-side until pricing is set.
3. `POST /admin/subscriptions/{id}/extend-trial` — move
   `trial_ends_at` by N days (cap TBD), for support goodwill.
4. `POST /admin/subscriptions/{id}/suspend` / `.../unsuspend` — abuse /
   non-payment handling, with `grace_ends_at` semantics from the resolver.
5. `PUT /admin/subscriptions/{id}/overrides/{feature_key}` — thin HTTP
   wrapper over the existing audited `set_entitlement_override`.

Explicitly out of scope until separately approved: payment collection,
invoicing the restaurant for Palate itself, dunning emails, and any
self-service checkout. Guest billing (restaurant billing its diners,
including direct-to-owner UPI) is a different system and is untouched.

## Decisions needed from Suraj (bulleted, one decision each)

- **Operator identity:** who is an operator (only Suraj? Nayak Labs team?)
  and how do they authenticate — e.g. a platform-admin flag on
  `UserProfile` granted manually in DB, an allowlist of emails in env
  config, or a separate operator token? (Recommendation: env allowlist
  of operator emails + existing Supabase auth, checked server-side on
  every `/admin/*` route; no new password system.)
- **Reactivation terms:** when an expired trial is reactivated before
  pricing exists, what plan/period does the operator grant (e.g.
  Starter for 30 days), and is a second free trial ever allowed?
- **Trial extension cap:** maximum days / maximum number of extensions
  per subscription, if any.
- **Suspension policy:** who may suspend, is a grace period mandatory,
  and does the owner get notified (email via existing Resend setup)?
- **Audit visibility:** should owners see operator actions in
  `GET /subscription/events`, or are operator events operator-only?
- **Pricing:** still TBD — operator reactivation must not hard-code any
  price; confirm the placeholder behaviour above until pricing is set.

Until these are decided, the honest product behaviour stays as-is:
expired restaurants are read-only (menu visible, data exportable,
ordering/billing writes blocked with a clear 403 code), plan change
returns `403 ACTIVATION_REQUIRES_OPERATOR`, and reactivation is a manual,
Suraj-approved out-of-band action.
