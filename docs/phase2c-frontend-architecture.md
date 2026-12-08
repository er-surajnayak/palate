# Phase 2C: Restaurant Dashboard Architecture

## Technology Stack

- **Framework:** Next.js 16 (App Router) + TypeScript (`strict: true`)
- **Design System:** IBM Carbon Design System (`@carbon/react`, `@carbon/icons-react`, `@carbon/styles`) with Light (`g10`) and Dark (`g90`) themes
- **State & Forms:** TanStack Query (`@tanstack/react-query`) with tenant-scoped query keys + React Hook Form + Zod
- **Auth & QR:** `@supabase/supabase-js` (live mode) + isolated `PALATE_ENV=local` RS256 development auth fixture + `qrcode` (PNG & SVG export)
- **API Types:** Generated directly from FastAPI OpenAPI (`frontend/openapi.json` → `frontend/src/lib/api-types.ts`) via `openapi-typescript`

## Pages & Workflows

1. **`/login`:** Sign In, Registration, Email Verification notice, Password Recovery, Google OAuth readiness, and clearly labeled Development Sign-In when `PALATE_ENV=local` and `PALATE_ENABLE_DEV_AUTH=true`.
2. **`/dashboard`:** Real API-derived overview metrics (items, categories, published menus, draft revisions, pending changes, active ingestion jobs, unavailable items, recent audit activity), restaurant/menu onboarding modals, and quick actions.
3. **`/dashboard/import`:** Universal multi-format drag-and-drop upload (images, PDFs, CSV, Excel, JSON), non-destructive default mode, async job polling, and ambiguous spreadsheet column-mapping correction + resume.
4. **`/dashboard/menu`:** Searchable & filterable Carbon `DataTable` (desktop) and card layout (mobile), inline edit modal, item creation, archive/restore, and scoped live availability toggle (`POST /availability/publish`) that leaves unrelated draft edits unpublished.
5. **`/dashboard/review`:** Side-by-side change-set diff viewer (`new_item`, `modified_item`, `removal_candidate`, `conflict`, `ambiguous_match`), approve-all-valid, explicit conflict/ambiguity resolution, preview, and atomic apply.
6. **`/dashboard/revisions`:** Draft vs. Live status cards, review & publish confirmation modal, revision timeline, and auditable rollback.
7. **`/dashboard/qr`:** Stable slug-based QR preview, copyable public URL, PNG/SVG download, and localhost development warning.
8. **`/m/[slug]`:** Unauthenticated public customer menu preview.
