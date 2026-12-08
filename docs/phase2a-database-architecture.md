# Phase 2A: PostgreSQL Database Architecture & Multi-Tenant Persistence

## Overview

Palate Phase 2A introduces a provider-independent PostgreSQL persistence layer (compatible with local PostgreSQL and Supabase) using **SQLAlchemy 2.0**, **Psycopg 3**, and **Alembic**.

## Entity-Relationship Diagram

```mermaid
erDiagram
    restaurants ||--o{ menus : owns
    restaurants ||--o{ menu_revisions : owns
    restaurants ||--o{ menu_item_index : owns
    restaurants ||--o{ ingestion_jobs : owns
    restaurants ||--o{ menu_change_sets : owns
    restaurants ||--o{ audit_logs : owns

    menus ||--o{ menu_revisions : has_revisions
    menus ||--o{ menu_item_index : indexes
    menus ||--o{ menu_change_sets : tracks
    menus }o--o| menu_revisions : current_draft
    menus }o--o| menu_revisions : current_published

    menu_revisions ||--o{ menu_item_index : projects
    menu_revisions ||--o| menu_revisions : parent_revision

    restaurants {
        uuid id PK
        string name
        string slug UK
        string currency
        string timezone
        string status
        timestamptz created_at
        timestamptz updated_at
    }

    menus {
        uuid id PK
        uuid restaurant_id FK
        string name
        uuid current_draft_revision_id FK
        uuid current_published_revision_id FK
        string status
        timestamptz created_at
        timestamptz updated_at
    }

    menu_revisions {
        uuid id PK
        uuid restaurant_id FK
        uuid menu_id FK
        int revision_number
        uuid parent_revision_id FK
        jsonb snapshot
        string schema_version
        string content_hash
        string review_status
        text change_reason
        timestamptz created_at
    }

    menu_item_index {
        uuid id PK
        uuid restaurant_id FK
        uuid menu_id FK
        uuid revision_id FK
        string persistent_item_id
        string item_name
        string category_name
        string subcategory_name
        string dietary_type
        string availability
        numeric base_price
        string currency
        boolean is_archived
    }

    ingestion_jobs {
        uuid id PK
        uuid restaurant_id FK
        uuid menu_id FK
        string mode
        string status
        jsonb source_filenames
        jsonb storage_refs
        jsonb extraction_metrics
        jsonb validation_results
        jsonb warnings
        text error_message
        timestamptz created_at
        timestamptz completed_at
    }

    menu_change_sets {
        uuid id PK
        uuid restaurant_id FK
        uuid menu_id FK
        int base_revision_number
        string base_content_hash
        string mode
        jsonb payload
        boolean applied
        uuid resulting_revision_id FK
        string idempotency_key
        timestamptz created_at
        timestamptz applied_at
    }

    audit_logs {
        uuid id PK
        uuid restaurant_id FK
        uuid menu_id FK
        uuid revision_id FK
        string action
        string actor
        jsonb details
        timestamptz created_at
    }
```

## Authoritative Snapshot vs. Derived Index

- **`menu_revisions.snapshot` (JSONB)** is the single authoritative immutable record of a menu at a given revision, storing all variants, add-ons, combos, allergens, and field-level provenance.
- **`menu_item_index`** is a derived relational projection generated transactionally inside `persist_draft_revision()` for fast filtering (`dietary_type`, `availability`, `base_price`, `category_name`). It is never edited independently.

## Menu Lifecycle & Concurrency Safety

1. **Lifecycle:** `Import → Draft → Review → Approved → Published`.
2. **Draft/Published Isolation:** `menus.current_draft_revision_id` and `menus.current_published_revision_id` are independent pointers. Editing a draft never alters the live published menu.
3. **Optimistic Concurrency & Row Locking:** `MenuLifecycleService` acquires row-level `FOR UPDATE` locks on `menus` and `menu_change_sets` and validates `revision_number` + `content_hash` before committing new revisions.
4. **Persistent Idempotency:** `menu_change_sets` enforces `UniqueConstraint(menu_id, idempotency_key)` and records `applied=True` + `resulting_revision_id` atomically.
5. **Auditable Rollback:** `rollback_to_revision()` creates a new immutable revision from a prior snapshot without deleting any historical revisions.

## Multi-Tenant Isolation & Future Supabase Auth

- Every tenant-owned table includes `restaurant_id` and composite indexes `(restaurant_id, ...)`.
- All repository methods require `restaurant_id` explicitly in `WHERE` clauses.
- **Supabase / PostgreSQL RLS Readiness:** Frontend clients must never receive unrestricted database access. In Phase 2B, backend service roles will connect via `DATABASE_URL`, while Supabase Row-Level Security policies can enforce `restaurant_id = auth.jwt() ->> 'restaurant_id'` on tenant tables for defense-in-depth.
