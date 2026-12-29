# PostgreSQL & Supabase Migration Handoff — Palate V1 (`0010` → `0012`)

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments` (off `origin/main` `d188f7a`, PR #21 merged)
**Source of Truth:** `alembic/versions/0010_billing_and_payments.py`, `alembic/versions/0011_billing_receipts_and_splits.py`, `alembic/versions/0012_analytics_ai_telemetry_and_bi.py`, and `backend/app/db/models.py`.
**Hosted Supabase Status:** **NOT executed.** Coordinate externally via `make cloud-migrate` before deploying `main` to Render staging (`scripts/start_staging.py` fails closed on Alembic head mismatch).

---

## 1. Exact Alembic Migration Sequence

```text
0009_order_session_auth              (merged on origin/main d188f7a)
  └─ 0010_billing_and_payments       (new tables: restaurant_billing_configs, bills, payment_records, refund_records)
       └─ 0011_billing_receipts_and_splits (altered tables: restaurant_billing_configs, bills)
            └─ 0012_analytics_ai_bi (head; file `0012_analytics_ai_telemetry_and_bi.py`; new tables: ai_interaction_events, dish_cost_profiles, scheduled_report_configs, scheduled_report_runs + 3 indexes)
```

Verified locally: `alembic heads` → `0012_analytics_ai_bi (head)` (20 chars; shortened from 34 chars to fit PostgreSQL `alembic_version.version_num VARCHAR(32)`).

### Commands to Review & Run (Integration Developer Only)

```bash
# 1. Verify target DB & inspect current revision (never print credentials)
alembic current
alembic heads

# 2. Local / CI PostgreSQL 17 upgrade + downgrade sanity check
alembic upgrade head
# Optional rollback check on disposable CI DB ONLY:
# alembic downgrade 0009_order_session_auth && alembic upgrade head

# 3. Hosted Supabase coordinated rollout (uses repo workflow)
make cloud-migrate   # runs alembic upgrade head + scripts/configure_supabase_rls.py
```

---

## 2. RLS & Tenant Isolation Model (Applies to All Tables Below)

- **Actual repository pattern:** Every Palate migration from `0004` through `0012` runs `ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;` with **no** permissive `anon` / `authenticated` PostgREST policies, producing **default-deny** for direct Supabase Data API/PostgREST access. `scripts/configure_supabase_rls.py` idempotently verifies/enables RLS on every table in `public`.
- **RLS Forced?** No (`FORCE ROW LEVEL SECURITY` is **not** enabled). FastAPI connects server-side with the privileged backend PostgreSQL connection and enforces authentication, role checks (`require_restaurant_role`, `require_chef_restaurant_access`, `require_non_chef_user`), and `restaurant_id` scoping in SQL queries.
- **Never expose** `SUPABASE_SERVICE_ROLE_KEY` or `DATABASE_URL` to frontend code.
- **Role matrix enforced by FastAPI:**
  - `OWNER`: Full read/write across billing config, bills, receipts, existing offline payments/refunds, analytics, dish costs, exports, scheduled reports, and portfolio.
  - `MANAGER`: Read billing config; manage bills, receipts, existing offline payments/refunds, analytics, dish costs, exports, scheduled reports, and portfolio. **Blocked (`403`)** from `PATCH /billing-config`.
  - `STAFF`: **Blocked (`403`)** from all billing, payment, receipt-management, analytics, and BI endpoints.
  - `CHEF` (Kitchen Manager): **Blocked (`403`)** from all billing, payment, receipt, analytics, BI, and portfolio endpoints. Allowed **only** on `/chef/restaurants/{id}/orders*` and price-free `/chef/restaurants/{id}/orders/{order_id}/kot.pdf` for assigned restaurants.
  - **Public / Guest:** Unauthenticated read-only receipt access on `/public/restaurants/{slug}/orders/{order_id}/receipt(.pdf)` strictly requires a valid, non-expired `X-Palate-Order-Session` header matching `orders.customer_session_token_hash` and `order_id`.

### Reference SQL Policy Template (ONLY if direct PostgREST access is ever introduced later)

```sql
-- Example only; NOT applied in migrations 0010–0012 because FastAPI is the sole data access layer.
CREATE POLICY tenant_select_manager_plus ON public.bills
  FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.restaurant_memberships m
      WHERE m.restaurant_id = bills.restaurant_id
        AND m.user_id = auth.uid()
        AND m.role IN ('owner', 'manager')
    )
  );
```

---

## 3. Migration `0010_billing_and_payments` (Parent: `0009_order_session_auth`)

**Payment Hold Note:** `payment_records` and `refund_records` belong to the preserved offline payment implementation (currently **ON HOLD**). No new payment features were added.

### 3.1 `restaurant_billing_configs` (New Table)
**Purpose:** 1:1 per-restaurant GST, tax, service charge, and invoice numbering settings.

| Column | Type | Nullable | Default | Constraints |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | — | PK |
| `restaurant_id` | `UUID` | NOT NULL | — | FK `restaurants(id) ON DELETE CASCADE`, UNIQUE `uq_billing_config_restaurant` |
| `legal_name` | `VARCHAR(255)` | NULL | — | — |
| `gstin` | `VARCHAR(32)` | NULL | — | — |
| `tax_inclusive` | `BOOLEAN` | NOT NULL | `false` | — |
| `tax_components` | `JSONB` | NOT NULL | `'[]'::jsonb` | Array of `{ "name": str, "bps": int }` |
| `service_charge_bps` | `INTEGER` | NOT NULL | `0` | CHECK `0 <= service_charge_bps <= 5000` (`ck_billing_config_service_bps`) |
| `invoice_prefix` | `VARCHAR(16)` | NOT NULL | `'INV'` | — |
| `receipt_header` | `TEXT` | NULL | — | — |
| `receipt_footer` | `TEXT` | NULL | — | — |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | — |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | ORM `onupdate=_utcnow` |

- **RLS:** Enabled (`ALTER TABLE restaurant_billing_configs ENABLE ROW LEVEL SECURITY;`).
- **Backfill:** `No backfill required — schema-only migration.` Service returns defaults when a restaurant has no row.
- **Affected APIs:** `GET /api/v1/restaurants/{id}/billing-config` (`MANAGER`+), `PATCH /api/v1/restaurants/{id}/billing-config` (`OWNER`).

### 3.2 `bills` (New Table)
**Purpose:** Order-linked bill ledger holding integer minor-unit totals and immutable frozen `receipt_snapshot` JSONB.

| Column | Type | Nullable | Default | Constraints |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | — | PK |
| `restaurant_id` | `UUID` | NOT NULL | — | FK `restaurants(id) ON DELETE CASCADE` |
| `order_id` | `UUID` | NOT NULL | — | Single-column FK `orders(id) ON DELETE CASCADE` (tenant-scoped by `restaurant_id` in FastAPI; composite FKs are on `payment_records` & `refund_records`) |
| `bill_number` | `VARCHAR(32)` | NOT NULL | — | UNIQUE `(restaurant_id, bill_number)` |
| `status` | `VARCHAR(32)` | NOT NULL | `'finalized'` | Application-enforced enum (no DB CHECK): `draft \| finalized \| partially_paid \| paid \| void \| refunded` |
| `currency` | `VARCHAR(8)` | NOT NULL | `'INR'` | — |
| `subtotal_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `discount_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `discount_reason` | `TEXT` | NULL | — | — |
| `service_charge_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `tax_breakdown` | `JSONB` | NOT NULL | `'[]'::jsonb` | Array of `{ "name", "bps", "amount_minor" }` |
| `tax_total_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `grand_total_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `paid_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `refunded_minor` | `INTEGER` | NOT NULL | `0` | CHECK `>= 0` |
| `receipt_snapshot` | `JSONB` | NOT NULL | `'{}'::jsonb` | Frozen restaurant/items/totals snapshot |
| `version` | `INTEGER` | NOT NULL | `1` | Optimistic version counter |
| `created_by`, `finalized_by`, `voided_by` | `VARCHAR(255)` | NULL | — | Actor emails |
| `finalized_at`, `voided_at` | `TIMESTAMPTZ` | NULL | — | — |
| `void_reason` | `TEXT` | NULL | — | — |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | — |

- **Unique & Indexes:** `uq_bills_rest_id (restaurant_id, id)` (enables tenant-safe composite FKs), `uq_bills_rest_bill_number (restaurant_id, bill_number)`, `ix_bills_rest_status_created (restaurant_id, status, created_at)`, partial UNIQUE `uq_bills_active_order (restaurant_id, order_id) WHERE status <> 'void'` (migration-defined partial unique index, matching `0009` convention; `uq_payment_records_rest_req` and `uq_refund_records_rest_req` follow the same pattern).
- **RLS:** Enabled.
- **Backfill:** `No backfill required — schema-only migration.`

### 3.3 `payment_records` (New Table — Preserved, ON HOLD)
- Composite FK `fk_payment_records_rest_bill`: `(restaurant_id, bill_id) → bills(restaurant_id, id) ON DELETE CASCADE` (guarantees tenant isolation at the database layer).
- Key columns: `id` UUID PK, `restaurant_id` UUID FK, `bill_id` UUID, `method` CHECK `IN ('cash', 'upi_offline', 'card_pos', 'other')`, `status` CHECK `IN ('recorded', 'refunded', 'voided')`, `amount_minor` INTEGER CHECK `> 0`, `reference_code` `VARCHAR(128)`, `notes` `TEXT`, `client_request_id` `VARCHAR(128)`, `recorded_by` UUID FK `user_profiles(id) ON DELETE SET NULL`, `recorded_by_email` `VARCHAR(255)`, `recorded_at`/`updated_at` `TIMESTAMPTZ`.
- Unique/Indexes: `uq_payment_records_rest_id (restaurant_id, id)`, `ix_payment_records_rest_bill_recorded`, `ix_payment_records_rest_method_recorded`, partial UNIQUE `uq_payment_records_rest_req (restaurant_id, client_request_id) WHERE client_request_id IS NOT NULL`.
- **RLS:** Enabled. Backfill: `No backfill required — schema-only migration.`

### 3.4 `refund_records` (New Table — Preserved, ON HOLD)
- Composite FKs: `fk_refund_records_rest_bill` → `bills(restaurant_id, id)` AND `fk_refund_records_rest_payment` → `payment_records(restaurant_id, id)` (both `ON DELETE CASCADE`).
- Key columns: `id` UUID PK, `restaurant_id`, `bill_id`, `payment_record_id`, `method` CHECK `IN ('cash', 'upi_offline', 'card_pos', 'other')`, `amount_minor` CHECK `> 0`, `reason` `TEXT NOT NULL`, `client_request_id` `VARCHAR(128)`, `actor_user_id` UUID FK `user_profiles(id) ON DELETE SET NULL`, `actor_email` `VARCHAR(255) NOT NULL`, `created_at` `TIMESTAMPTZ`.
- Indexes: `ix_refund_records_rest_bill`, partial UNIQUE `uq_refund_records_rest_req`.
- **RLS:** Enabled. Backfill: `No backfill required — schema-only migration.`

- **Downgrade (`0010`):** Drops `refund_records`, `payment_records`, `bills`, `restaurant_billing_configs` in reverse FK order. Safe only before production financial records exist.

---

## 4. Migration `0011_billing_receipts_and_splits` (Parent: `0010_billing_and_payments`)

### 4.1 Altered Table: `restaurant_billing_configs`
Added columns:
- `state` `VARCHAR(120)` NULL
- `pin_code` `VARCHAR(32)` NULL
- `tagline` `VARCHAR(255)` NULL
- `show_gstin` `BOOLEAN` NOT NULL DEFAULT `true`
- `rounding_mode` `VARCHAR(32)` NOT NULL DEFAULT `'none'` + CHECK `ck_billing_config_rounding_mode` `IN ('none', 'nearest_rupee', 'floor_rupee', 'ceil_rupee')`
- `kot_header` `TEXT` NULL
- `receipt_terms` `TEXT` NULL
- `receipt_return_message` `TEXT` NULL
- `show_receipt_qr` `BOOLEAN` NOT NULL DEFAULT `false`
- `paper_width_mm` `INTEGER` NOT NULL DEFAULT `80` + CHECK `ck_billing_config_paper_width` `IN (58, 80, 210)`

### 4.2 Altered Table: `bills`
Added columns:
- `discount_type` `VARCHAR(16)` NOT NULL DEFAULT `'flat'` + CHECK `ck_bills_discount_type` `IN ('flat', 'percent')`
- `discount_bps` `INTEGER` NOT NULL DEFAULT `0` + CHECK `ck_bills_discount_bps_range` `0 <= discount_bps <= 10000`
- `round_off_minor` `INTEGER` NOT NULL DEFAULT `0` (signed paise)
- `customer_name` `VARCHAR(120)` NULL
- `split_config` `JSONB` NULL (`{ "mode": "equal"|"by_item", "num_ways": int, "total_minor": int, "shares": [{ "label", "amount_minor", "item_names": [] }] }`)

- **RLS:** Already enabled on both tables in `0010`.
- **Backfill:** `No backfill required — schema-only migration.` Server defaults cleanly populate any pre-existing rows without data transformation.
- **Downgrade (`0011`):** Drops the 4 added CHECK constraints and 15 added columns.
- **Affected APIs:** `GET/PATCH /billing-config`, `POST /orders/{order_id}/bill`, `POST /bills/{bill_id}/refresh`, `POST /bills/{bill_id}/finalize`, `POST /bills/{bill_id}/split`, `GET /bills/{bill_id}/receipt`, `GET /bills/{bill_id}/receipt.pdf`, `GET /public/restaurants/{slug}/orders/{order_id}/receipt(.pdf)`, `GET /chef/restaurants/{id}/orders/{order_id}/kot.pdf`, `GET /restaurants/{id}/orders/{order_id}/kot.pdf`.

---

## 5. Migration `0012_analytics_ai_bi` (Parent: `0011_billing_receipts_and_splits`, file `0012_analytics_ai_telemetry_and_bi.py`)

### 5.1 `ai_interaction_events` (New Table)
**Purpose:** Privacy-conscious, append-only Ask Palate telemetry (scrubbed queries, tokens, latency, real costs, verified order conversions).

| Column | Type | Nullable | Default | Constraints |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | — | PK |
| `restaurant_id` | `UUID` | NOT NULL | — | FK `restaurants(id) ON DELETE CASCADE` |
| `menu_id` | `UUID` | NULL | — | FK `menus(id) ON DELETE SET NULL` |
| `session_id` | `UUID` | NULL | — | FK `conversation_sessions(id) ON DELETE SET NULL` |
| `order_id` | `UUID` | NULL | — | FK `orders(id) ON DELETE SET NULL` |
| `event_type` | `VARCHAR(48)` | NOT NULL | — | CHECK `IN ('conversation_turn','recommendation_served','recommendation_click','shortlist_add','order_conversion','unfulfilled_request')` |
| `intent_category` | `VARCHAR(64)` | NULL | — | — |
| `scrubbed_query` | `VARCHAR(240)` | NULL | — | Emails/phones redacted before insert |
| `recommended_item_ids`, `dietary_preferences`, `taste_preferences` | `JSONB` | NOT NULL | `'[]'::jsonb` | String arrays |
| `accepted_item_id` | `VARCHAR(128)` | NULL | — | — |
| `unfulfilled_reason` | `VARCHAR(128)` | NULL | — | — |
| `model_name` | `VARCHAR(128)` | NULL | — | — |
| `prompt_tokens`, `completion_tokens`, `embedding_calls`, `estimated_cost_micros`, `latency_ms` | `INTEGER` | NOT NULL | `0` | Each CHECK `>= 0` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | — |

- **Indexes:** `ix_ai_events_rest_created`, `ix_ai_events_rest_type_created`, `ix_ai_events_session`.
- **RLS:** Enabled. Backfill: `No backfill required — schema-only migration.`

### 5.2 `dish_cost_profiles` (New Table)
**Purpose:** Optional per-dish ingredient costs driving Menu Engineering (`Stars / Plowhorses / Puzzles / Dogs`).
- Columns: `id` UUID PK, `restaurant_id` UUID FK `restaurants(id) ON DELETE CASCADE`, `item_id` `VARCHAR(128) NOT NULL`, `item_name` `VARCHAR(255) NOT NULL`, `ingredient_cost_minor` `INTEGER NOT NULL` CHECK `>= 0`, `currency` `VARCHAR(8)` default `'INR'`, `notes` `TEXT`, `updated_by` `VARCHAR(255)`, `created_at`/`updated_at` `TIMESTAMPTZ`.
- Unique/Indexes: `uq_dish_cost_rest_item (restaurant_id, item_id)`, `ix_dish_cost_rest`.
- **RLS:** Enabled. Backfill: `No backfill required — schema-only migration.`

### 5.3 `scheduled_report_configs` & `scheduled_report_runs` (New Tables)
**Purpose:** Recurring analytics export configs (`in_app_archive`, no external email provider) and execution audit history.
- `scheduled_report_configs`: `id`, `restaurant_id` FK CASCADE, `name` `VARCHAR(160)`, `report_category` CHECK `IN ('revenue','items','tables','bills')`, `export_format` CHECK `IN ('csv','xlsx','pdf')`, `cadence` CHECK `IN ('daily','weekly','monthly')`, `window_days` CHECK `1..365` default `7`, `timezone` default `'Asia/Kolkata'`, `delivery_mode` default `'in_app_archive'`, `recipient_label`, `is_active` default `true`, `last_run_at`, `next_run_at`, `created_by`, `created_at`, `updated_at`.
- `scheduled_report_runs`: `id`, `restaurant_id` FK CASCADE, `config_id` single-column FK `scheduled_report_configs(id) ON DELETE CASCADE` (tenant-scoped by `restaurant_id` in FastAPI), `status` CHECK `IN ('queued','completed','failed')`, `report_category`, `export_format`, `row_count` default `0`, `summary_payload` `JSONB` default `'{}'`, `error_message` `TEXT`, `started_at`, `completed_at`, `created_at`.
- **RLS:** Enabled on both. Backfill: `No backfill required — schema-only migration.`

### 5.4 New Indexes on Existing Tables (`0012`)
- `ix_orders_rest_created` on `orders (restaurant_id, created_at)`
- `ix_order_items_rest_created` on `order_items (restaurant_id, created_at)`
- `ix_order_items_rest_item` on `order_items (restaurant_id, item_id)`

---

## 6. OpenAPI & Deployment Order

- `frontend/openapi.json` (`117` paths, zero warnings) and `frontend/src/lib/api-types.ts` are regenerated.
- **Deployment order:** Apply `0010 → 0011 → 0012` **before** deploying backend code (Render `start_staging.py` fails closed on head mismatch).

---

## 7. PostgreSQL Integration Test Checklist (Not Yet Executed — Local Postgres & Docker Offline)

**Audit Update (2026-12-28):** `backend/app/db/models.py` now declares all 3 `0012` indexes (`ix_orders_rest_created`, `ix_order_items_rest_created`, `ix_order_items_rest_item`); the guaranteed CI crash in `tests/test_receipts_and_kot.py` (`dev_auth.mint_token` → `dev_auth.issue_token`) and the 3 PostgreSQL 17 `begin_nested()` savepoint bugs (`intelligence/service.py`, `routers/orders.py`, `scheduled_reports.py`) have been fixed. Local execution remains **blocked** (`psql`/`pg_isready` absent, Docker Desktop failed to start within 90s with `DOCKER_FAILED_TO_START`, Windows reported paging-file exhaustion). Hosted Supabase `make cloud-migrate` was **NOT** run.

- [ ] `alembic upgrade head` from `0009` on PostgreSQL 17
- [ ] `alembic downgrade 0009_order_session_auth && alembic upgrade head` on disposable CI DB
- [ ] `scripts/configure_supabase_rls.py` confirms `relrowsecurity = true` for all 8 new tables (`0010` + `0012`)
- [ ] `tests/test_billing_payments.py::test_postgres_integration_*` (3 tests: RLS, split-tender/refunds/RBAC/isolation, concurrent payment advisory locking)
- [ ] `tests/test_receipts_and_kot.py::test_postgres_integration_receipt_snapshot_immutability_and_guest_auth`
- [ ] `tests/test_analytics_and_bi.py::test_postgres_integration_analytics_rls_and_rbac`
- [ ] `tests/test_chef_orders_kds.py::test_postgres_integration_*` (3 tests)
- [ ] `tests/test_phase4b_conversations.py` (9 tests — verifies Ask Palate telemetry inserts cleanly into Postgres `ai_interaction_events`)
