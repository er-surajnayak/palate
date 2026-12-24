# Palate — Database Architecture

> **Baseline Provenance:** Covers all **16 SQLAlchemy 2.0 / PostgreSQL 17 tables** in `backend/app/db/models.py` and Alembic migrations `0001`–`0007`. Migrations `0001`–`0006` are on `origin/main` (`67717d5`); migration `0007_step2_stabilization` is committed locally on `step2/platform-stabilization` / current branch (`d092810`) and has **not yet** been applied to hosted Supabase.

---

## 1. Engine & Session Configuration (`backend/app/db/session.py`)

- **ORM / Driver:** SQLAlchemy 2.0 `DeclarativeBase` + Psycopg 3 (`postgresql+psycopg://`).
- **Connection Pooling:** `pool_size=5` (`DATABASE_POOL_SIZE`; `2` on Render Free), `max_overflow=10` (`DATABASE_MAX_OVERFLOW`; `1` on Render Free), `pool_pre_ping=True`, `hide_parameters=True` (redacts bound tokens/params from error logs), `echo=False`.
- **Transaction Scope:** `autoflush=False`, `expire_on_commit=False`; `get_db_session` commits on request success, rolls back on exception, and always closes.

---

## 2. Entity-Relationship Diagram (All 16 Tables)

```mermaid
erDiagram
  restaurants ||--o{ menus : "owns"
  restaurants ||--o{ restaurant_memberships : "grants access"
  user_profiles ||--o{ restaurant_memberships : "holds"
  restaurants ||--o{ restaurant_tables : "configures"
  restaurants ||--o{ qr_visit_events : "records"
  restaurant_tables ||--o{ qr_visit_events : "attributes"
  menus ||--o{ qr_visit_events : "tracks"
  menus ||--o{ menu_revisions : "versions"
  menu_revisions ||--o{ menu_revisions : "parent_revision_id"
  menu_revisions ||--o{ menu_item_index : "projects"
  menus ||--o{ ingestion_jobs : "ingests"
  menu_revisions ||--o{ ingestion_jobs : "resulting_revision"
  menu_change_sets ||--o{ ingestion_jobs : "resulting_change_set"
  menus ||--o{ menu_change_sets : "diffs"
  menu_revisions ||--o{ menu_change_sets : "applied_revision"
  restaurants ||--o{ audit_logs : "audits"
  menus ||--o{ audit_logs : "tracks"
  menu_revisions ||--o{ audit_logs : "logs"
  menus ||--o{ conversation_sessions : "grounds"
  restaurant_tables ||--o{ conversation_sessions : "table_id"
  conversation_sessions ||--o{ conversation_requests : "replays"
  menus ||--o{ menu_item_embeddings : "embeds"
  menus ||--o{ embedding_sync_jobs : "syncs"
  menu_revisions ||--o{ embedding_sync_jobs : "targets"
  restaurants ||--o{ menu_studio_sessions : "scopes"
  menus ||--o{ menu_studio_sessions : "targets"
  user_profiles ||--o{ menu_studio_sessions : "owns"

  restaurants {
    uuid id PK
    string slug UK
    string currency
    string timezone
    jsonb branding_metadata
    string logo_storage_key
    string cover_storage_key
  }
  user_profiles {
    uuid id PK
    string email UK
    bool is_active
  }
  restaurant_memberships {
    uuid id PK
    uuid restaurant_id FK
    uuid user_id FK
    string role
  }
  menus {
    uuid id PK
    uuid restaurant_id FK
    string name
    uuid current_draft_revision_id FK
    uuid current_published_revision_id FK
  }
  menu_revisions {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    int revision_number
    uuid parent_revision_id FK
    jsonb snapshot
    string content_hash
    string review_status
  }
  menu_item_index {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    uuid revision_id FK
    string persistent_item_id
    numeric base_price
    string dietary_type
    string availability
  }
  ingestion_jobs {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    string mode
    string status
    string idempotency_key
    int attempt_count
  }
  menu_change_sets {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    int base_revision_number
    string base_content_hash
    jsonb payload
    bool applied
  }
  audit_logs {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    uuid revision_id FK
    string action
    string actor
  }
  restaurant_tables {
    uuid id PK
    uuid restaurant_id FK
    string public_code UK
    string name
    string section
    bool is_archived
  }
  qr_visit_events {
    uuid id PK
    uuid restaurant_id FK
    uuid table_id FK
    uuid menu_id FK
    string event_type
    string anonymous_session_id
  }
  conversation_sessions {
    uuid id PK
    string session_token UK
    uuid restaurant_id FK
    uuid menu_id FK
    uuid table_id FK
    jsonb messages
    jsonb preferences
    timestamptz expires_at
  }
  conversation_requests {
    uuid id PK
    uuid session_id FK
    string request_id
    string payload_hash
    uuid revision_id
    jsonb response
  }
  menu_item_embeddings {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    string item_id
    string content_fingerprint
    string embedding_model
    jsonb vector
  }
  embedding_sync_jobs {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    uuid revision_id FK
    string embedding_model
    string status
    int attempt_count
  }
  menu_studio_sessions {
    uuid id PK
    uuid restaurant_id FK
    uuid menu_id FK
    uuid user_id FK
    jsonb messages
    jsonb pending_proposal
    string status
  }
```

---

## 3. Complete Table Reference

| # | Table (`ORM Class`) | Migration | PK / Notable FKs | Unique Constraints & Key Indexes |
|---|---|---|---|---|
| 1 | `restaurants` (`Restaurant`) | `0001` (+`0002`, `0005`) | PK `id` | Unique `slug` (`ix_restaurants_slug`) |
| 2 | `menus` (`Menu`) | `0001` (+`0007`) | PK `id`; FK `restaurant_id -> restaurants.id (CASCADE)`; circular alter FKs `current_draft_revision_id` (`fk_menus_draft_rev`) & `current_published_revision_id` (`fk_menus_pub_rev`) `-> menu_revisions.id (SET NULL)` | `uq_menus_restaurant_name(restaurant_id, name)`; **`uq_menus_id_restaurant(id, restaurant_id)`** (`0007`); `ix_menus_restaurant_id` |
| 3 | `menu_revisions` (`MenuRevision`) | `0001` (+`0007`) | PK `id`; FKs `restaurant_id`, `menu_id`, `parent_revision_id (SET NULL)`; **`fk_menu_revisions_menu_tenant(menu_id, restaurant_id) -> menus`** (`0007`) | `uq_revisions_menu_rev_num(menu_id, revision_number)`; **`uq_revisions_id_restaurant(id, restaurant_id)`** (`0007`); `ix_revisions_tenant_menu` |
| 4 | `menu_item_index` (`MenuItemIndex`) | `0001` (+`0007`) | PK `id`; FKs `restaurant_id`, `menu_id`, `revision_id`; **`fk_menu_item_index_rev_tenant(revision_id, restaurant_id) -> menu_revisions`** (`0007`) | `uq_item_index_rev_item(revision_id, persistent_item_id)`; `ix_item_index_tenant_rev`; `ix_item_index_dietary_avail` |
| 5 | `ingestion_jobs` (`IngestionJob`) | `0001` (+`0002`, `0007`) | PK `id`; FKs `restaurant_id`, `menu_id (SET NULL)`, `resulting_revision_id (SET NULL)`, `resulting_change_set_id (SET NULL)` | **`uq_ingestion_jobs_menu_idempotency(restaurant_id, menu_id, idempotency_key)`** (`0007`, replacing `0002` restaurant-wide key); `ix_ingestion_jobs_tenant`; `ix_ingestion_jobs_queue(status, locked_until, created_at)` |
| 6 | `menu_change_sets` (`MenuChangeSetRecord`) | `0001` (+`0007`) | PK `id`; FKs `restaurant_id`, `menu_id`, `resulting_revision_id (SET NULL)`; **`fk_menu_change_sets_menu_tenant(menu_id, restaurant_id) -> menus`** (`0007`) | `uq_changesets_menu_idempotency(menu_id, idempotency_key)`; `ix_changesets_tenant_menu` |
| 7 | `audit_logs` (`AuditLog`) | `0001` | PK `id`; FKs `restaurant_id (CASCADE)`, `menu_id (SET NULL)`, `revision_id (SET NULL)` | `ix_audit_logs_tenant_created(restaurant_id, created_at)` |
| 8 | `user_profiles` (`UserProfile`) | `0002` | PK `id` (Supabase Auth `sub` UUID, no default) | Unique `email` (`ix_user_profiles_email`) |
| 9 | `restaurant_memberships` (`RestaurantMembership`) | `0002` (+`0007`) | PK `id`; FKs `restaurant_id (CASCADE)`, `user_id -> user_profiles.id (CASCADE)` | `uq_membership_rest_user(restaurant_id, user_id)`; **`ck_restaurant_memberships_role`: `role IN ('owner','manager','staff')`** (`0007`); `ix_memberships_user` |
| 10 | `conversation_sessions` (`ConversationSession`) | `0003` (+`0005`, `0007`) | PK `id`; FKs `restaurant_id`, `menu_id`, `table_id -> restaurant_tables.id (SET NULL)`; **`fk_conv_sessions_menu_tenant(menu_id, restaurant_id) -> menus`** (`0007`) | Unique `session_token`; `ix_conv_sessions_rest_menu`; `ix_conv_sessions_expires` |
| 11 | `menu_item_embeddings` (`MenuItemEmbedding`) | `0003` (+`0007`) | PK `id`; FKs `restaurant_id`, `menu_id`; **`fk_item_embeddings_menu_tenant(menu_id, restaurant_id) -> menus`** (`0007`) | `uq_item_embedding_model(menu_id, item_id, embedding_model)`; `ix_item_embeddings_rest_menu` |
| 12 | `conversation_requests` (`ConversationRequest`) | `0004` | PK `id`; FK `session_id -> conversation_sessions.id (CASCADE)` | `uq_conv_request_id(session_id, request_id)` |
| 13 | `restaurant_tables` (`RestaurantTable`) | `0005` (+`0007`) | PK `id`; FK `restaurant_id (CASCADE)` | Unique `public_code`; **`uq_tables_id_restaurant(id, restaurant_id)`** (`0007`, target ready for future child composite FKs); partial unique `uq_restaurant_tables_active_name` on `(restaurant_id, COALESCE(LOWER(TRIM(section)), ''), LOWER(TRIM(name))) WHERE is_archived = false`; `ix_restaurant_tables_rest_status` |
| 14 | `qr_visit_events` (`QrVisitEvent`) | `0005` | PK `id`; FKs `restaurant_id`, `table_id (SET NULL)`, `menu_id (SET NULL)` | `ix_qr_events_rest_occurred`; `ix_qr_events_rest_table`; `ix_qr_events_session` |
| 15 | `embedding_sync_jobs` (`EmbeddingSyncJob`) | `0006` (+`0007`) | PK `id`; FKs `restaurant_id`, `menu_id`, `revision_id`; **`fk_emb_sync_jobs_menu_tenant(menu_id, restaurant_id) -> menus`** (`0007`) | Partial unique `uq_emb_sync_active_menu(menu_id, revision_id, embedding_model) WHERE status IN ('queued','running')`; `ix_emb_sync_jobs_queue`; `ix_emb_sync_jobs_menu` |
| 16 | `menu_studio_sessions` (`MenuStudioSession`) | `0006` (+`0007`) | PK `id`; FKs `restaurant_id (CASCADE)`, `menu_id (SET NULL)`, `user_id -> user_profiles.id (CASCADE)`; **`fk_studio_sessions_menu_tenant(menu_id, restaurant_id) -> menus (NO ACTION)`** (`0007`, `NO ACTION` because `menu_id` is nullable while `restaurant_id` is NOT NULL) | `ix_studio_sessions_rest_user(restaurant_id, user_id, updated_at)` |

*(Bold entries denote hardening added in local migration `0007_step2_stabilization_security.py`.)*

---

## 4. Alembic Migration History

| Revision | File | Key Changes | Hosted Supabase Status |
|---|---|---|---|
| `0001_phase2a_initial` | `0001_phase2a_initial_schema.py` | 7 core tables + circular draft/published FKs | Applied |
| `0002_phase2b_auth_and_jobs` | `0002_phase2b_auth_and_jobs.py` | `branding_metadata`, async worker/lease/idempotency columns on `ingestion_jobs`, `user_profiles`, `restaurant_memberships` | Applied |
| `0003_phase4b_ai` | `0003_phase4b_conversations_and_embeddings.py` | `conversation_sessions`, `menu_item_embeddings` | Applied |
| `0004_phase5a_requests` | `0004_phase5a_request_replay.py` | `conversation_requests` (+ RLS) | Applied |
| `0005_r1_r2_workspace` | `0005_r1_r2_workspace_tables_qr_analytics.py` | 11 restaurant profile/asset cols, `restaurant_tables` (+ RLS), `qr_visit_events` (+ RLS), `conversation_sessions.table_id` | Applied |
| `0006_r3_studio_emb` | `0006_r3_studio_and_embeddings.py` | `embedding_sync_jobs` (+ RLS), `menu_studio_sessions` (+ RLS) | Inferred applied (`make cloud-status` pending re-verification) |
| `0007_step2_stabilization` | `0007_step2_stabilization_security.py` | RLS backfill on `0001`–`0003` tables, 3 composite parent unique keys, 7 composite tenant FKs, menu-scoped ingestion idempotency, role `CHECK` | **Local only** (awaiting approval before cloud migrate) |

---

## 5. Row-Level Security (RLS) & Tenant Isolation

1. **Deny-All Default for Supabase PostgREST:** All 16 application tables enable `ROW LEVEL SECURITY` with **zero permissive `CREATE POLICY` statements**, blocking all direct `anon` and `authenticated` PostgREST API access.
2. **Dual Enforcement:**
   - `scripts/configure_supabase_rls.py` iterates all `relkind = 'r'` tables in `public` (including `alembic_version`), executes `ENABLE ROW LEVEL SECURITY`, and asserts `pg_class.relrowsecurity = true`.
   - Migration `0007` backfills `ENABLE ROW LEVEL SECURITY` directly inside Alembic so fresh PostgreSQL/Supabase databases receive complete RLS automatically. (`0007.downgrade()` drops the added constraints/FKs/check while intentionally keeping RLS enabled.)
3. **Transaction-Local Session GUC:** `require_restaurant_role` (`backend/app/auth/dependencies.py`) runs `SELECT set_config('app.current_restaurant_id', :rid, true)` on every authorized restaurant request, preparing the DB session for a future non-owner `NOBYPASSRLS` runtime role.
4. **Current Limitation:** Runtime FastAPI connects via the schema-owner DB role (which bypasses RLS); tenant isolation today is enforced by application-layer membership checks, repository scoping, and `0007` composite tenant FKs.

---

## 6. Authoritative Menu Snapshot & Lifecycle Model

`menu_revisions.snapshot` (JSONB, `schema_version="1.4"`, validated via Pydantic `RestaurantMenu`) is the **single authoritative source of truth**. `menu_item_index` is a derived relational projection rebuilt atomically inside the same transaction (`MenuItemIndexRepository.rebuild_for_revision`).

### 6.1 Key Mechanisms (`backend/app/services/persistence/lifecycle_service.py`)
- **Immutable Revisions:** Existing `menu_revisions` rows are never updated in place. Every edit, import, approval, availability publish, or rollback inserts a new row with `revision_number = latest + 1`, `parent_revision_id`, and `id_origin = IdOrigin.PERSISTENT` stamped on every item.
- **Independent Draft & Published Pointers:** `menus.current_draft_revision_id` and `menus.current_published_revision_id` evolve independently. Customers only ever read `current_published_revision_id`.
- **SHA-256 Content Hash:** `RestaurantMenu.compute_content_hash()` hashes `model_dump_json(exclude={"extracted_at", "reviewed_at"})` to detect content drift independently of timestamps.
- **Optimistic Concurrency (`409 Conflict`):** `persist_draft_revision` and `apply_manual_updates` check `expected_revision_number`; `apply_persisted_change_set` checks **both** `base_revision_number` and `base_content_hash`. Any mismatch raises `ConcurrencyConflictError` → HTTP `409 Conflict`.
- **Atomic Change-Set Application:** Locks both `menus` and `menu_change_sets` with `SELECT ... FOR UPDATE`, applies `apply_change_set`, inserts a new draft revision, marks `applied = True` with `applied_at` and `resulting_revision_id`, and writes `AuditLog(action="change_set_applied")`. Already-applied change sets return `(existing_rev, True)` idempotently and reject further edit calls with `409`.
- **Idempotency Keys:**
  - `ingestion_jobs`: HTTP `Idempotency-Key` scoped per `(restaurant_id, menu_id, idempotency_key)` (`0007`).
  - `menu_change_sets`: `uq_changesets_menu_idempotency(menu_id, idempotency_key)`.
  - `conversation_requests`: `uq_conv_request_id(session_id, request_id)` storing `payload_hash` + `revision_id` + cached `response` (reset/end tombstones with `response={}` and returns `409` on replay).
- **Scoped Live Availability Publish:** `publish_availability_updates` applies `ChangeAvailabilityOp` directly to the current published snapshot (creating a new reviewed published revision + enqueueing embedding sync) without publishing unrelated draft edits. If a diverged draft exists, it also applies the matching availability updates to the draft as a second immutable revision (`synced_rev_num = new_pub_rev.revision_number + 1`).
- **Non-Destructive Rollback:** `rollback_to_revision` clones `target_rev.snapshot` into a brand-new revision (requiring `review_status == "reviewed"` when `publish=True`), preserves full history, optionally advances `current_published_revision_id` + enqueues embedding sync, and writes `AuditLog(action="revision_rollback")`.

---

## 7. Related Documentation
- [Master PRD](../PRD.md)
- [System Architecture](SYSTEM_ARCHITECTURE.md)
- [AI, Embedding & RAG Architecture](AI_AND_RAG_ARCHITECTURE.md)
- [User Flows](USER_FLOWS.md)
