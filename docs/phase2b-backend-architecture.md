# Phase 2B: Backend API, Authentication, Async Worker & Storage Architecture

## FastAPI Application (`backend/app/api/`)

- **Application Factory & Lifespan ([main.py](file:///Users/surajnayak/palate/backend/app/api/main.py)):** Manages SQLAlchemy engine lifecycle, injects `TokenVerifier`, `AuthProviderClient`, `ObjectStorage`, and `SlidingWindowRateLimiter`, and exposes `/health` and `/ready`.
- **Middleware & Error Handling:** Assigns `X-Request-ID` to every request/response, enforces explicit `PALATE_CORS_ORIGINS` allowlists, and maps `ConcurrencyConflictError` → `409`, `LookupError`/`KeyError` → `404`, `StorageSecurityError`/`ValueError` → `400`, and unhandled exceptions → safe `500` without secret leakage.
- **Versioned API Routes (`/api/v1`):**
  - `/auth`: `signup`, `login`, `refresh`, `recover`, `google-url`, `me`
  - `/restaurants`: atomic restaurant + owner membership creation, list, get, update, memberships
  - `/restaurants/{restaurant_id}/menus`: create/list menus, draft/published/revision history, typed manual operations (`409` on stale revision), review/approve, publish, rollback
  - `/restaurants/{restaurant_id}/menus/{menu_id}/ingestion-jobs`: multipart multi-file upload (`202 Accepted` + `Idempotency-Key` + rate limiting), job status, column-mapping resume, cancel
  - `/restaurants/{restaurant_id}/menus/{menu_id}/change-sets`: get, preview, approve/reject, approve-all, resolve conflict/ambiguous match, apply
  - `/public/restaurants/{slug}`: unauthenticated customer endpoints returning only published, non-archived menu data (excluding drafts, audit logs, change sets, private file refs, extraction metadata, and memberships)

## Authentication & RBAC (`backend/app/auth/`)

- **JWT Verification ([jwt_verifier.py](file:///Users/surajnayak/palate/backend/app/auth/jwt_verifier.py)):** `SupabaseJWKSValidator` validates RS256/ES256 signatures using cached JWKS (`PyJWKClient`), enforcing `exp`, `sub`, `aud`, and `iss`.
- **RBAC ([dependencies.py](file:///Users/surajnayak/palate/backend/app/auth/dependencies.py)):** `require_restaurant_role()` derives authorization from verified user identity + PostgreSQL `restaurant_memberships` (`owner > manager > staff`). `staff` is restricted to availability updates; `manager` handles menu edits/review/publication; `owner` manages restaurant settings.

## Asynchronous Ingestion Worker (`backend/app/workers/ingestion_worker.py`)

- PostgreSQL-backed queue using `SELECT ... FOR UPDATE SKIP LOCKED` (no Redis/Celery/Kafka).
- Supports lease expiration (`locked_until`) and heartbeat recovery for crashed workers, bounded retries (`max_attempts`), `needs_review` pause/resume for ambiguous spreadsheet columns, and persistent idempotency.

## Private Object Storage (`backend/app/storage/`)

- Provider-independent `ObjectStorage` protocol with `LocalObjectStorage` (development) and `SupabaseObjectStorage` (hosted).
- Enforces restaurant-scoped keys (`restaurants/{restaurant_id}/{uuid}_{filename}`), extension/MIME/size checks, path-traversal prevention, and cross-restaurant access blocking.
