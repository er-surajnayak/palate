# Palate — End-to-End User Flows

All **16 core workflows** below map directly to actual frontend routes, FastAPI `/api/v1` endpoints, backend services, PostgreSQL tables, and error/recovery states.

---

## 1. Restaurant Registration & Onboarding

```mermaid
sequenceDiagram
  actor Owner
  participant UI as "/login & /reset-password"
  participant API as "FastAPI /api/v1/auth"
  participant GoTrue as "Supabase Auth"
  participant DB as "PostgreSQL (user_profiles)"

  Owner->>UI: Submit email, password, full name (Register tab)
  UI->>API: POST /api/v1/auth/signup
  API->>GoTrue: POST /signup (anon key)
  GoTrue-->>Owner: Verification email (2/hr free-tier limit)
  Owner->>UI: Sign In (or Continue with Google -> /auth/google-url)
  UI->>API: POST /api/v1/auth/login
  API->>GoTrue: POST /token?grant_type=password
  GoTrue-->>UI: access_token + refresh_token
  UI->>API: GET /api/v1/auth/me (Bearer JWT)
  API->>DB: Verify JWKS + JIT upsert user_profiles (savepoint)
  DB-->>UI: UserProfileResponse -> redirect /dashboard
```

*Recovery:* `429` rate limit shows retry feedback; expired access token triggers single-flight `POST /api/v1/auth/refresh`; password recovery routes hash fragment (`type=recovery`) to `/reset-password` → `POST /api/v1/auth/reset-password`.

---

## 2. Restaurant & Menu Creation

```mermaid
sequenceDiagram
  actor Owner
  participant UI as "/dashboard or /dashboard/restaurants"
  participant API as "FastAPI /restaurants & /menus"
  participant DB as "PostgreSQL"

  Owner->>UI: Click New Restaurant (name, slug, currency)
  UI->>API: POST /api/v1/restaurants
  API->>DB: Insert restaurants + restaurant_memberships (role="owner")
  DB-->>UI: 201 RestaurantResponse (409 on duplicate slug)
  Owner->>UI: Click New Menu (name)
  UI->>API: POST /api/v1/restaurants/{id}/menus
  API->>DB: Insert menus (current_draft/published = null)
  DB-->>UI: 201 MenuResponse -> refresh sidebar selectors
```

---

## 3. Menu Import (Image / PDF / CSV / Excel / JSON)

```mermaid
sequenceDiagram
  actor Manager
  participant UI as "/dashboard/import"
  participant API as "FastAPI /ingestion-jobs"
  participant Store as "ObjectStorage (Private)"
  participant DB as "PostgreSQL (ingestion_jobs)"
  participant Worker as "IngestionJobWorker"

  Manager->>UI: Choose mode (create_new / merge_update / full_replacement) + drop files
  UI->>API: POST /api/v1/restaurants/{id}/menus/{mid}/ingestion-jobs (Idempotency-Key)
  API->>API: Validate count (<=20), 64KiB stream size limit, MIME, magic bytes
  API->>Store: Put restaurants/{id}/{uuid}_{name} (cleanup batch on error)
  API->>DB: Insert ingestion_jobs (status="queued", menu-scoped idempotency)
  API-->>UI: 202 IngestionJobResponse (UI polls every 2.5s)
  Worker->>DB: Claim job (FOR UPDATE SKIP LOCKED, 120s lease)
  Worker->>Store: Download uploaded files
```

*Error paths:* `400` bad magic bytes / extension, `429` ingest limit (`10/min`), `503` storage/AI misconfig. On Render Free staging, jobs stay `queued` until an operator-hosted worker runs.

---

## 4. AI Extraction & Spreadsheet Column-Mapping Review

```mermaid
flowchart TD
  Claim["Worker Claims IngestionJob"] --> Route{"Adapter Routing"}
  Route -->|"JPG / PNG / WEBP"| Img["ImageMenuAdapter -> ExtractionCache -> Gemini 2.5 Flash (v3)"]
  Route -->|"PDF"| Pdf["PdfMenuAdapter (PyMuPDF): text>=40 chars? Regex parser : Render 150 DPI -> ImageMenuAdapter"]
  Route -->|"CSV / XLSX"| Tab["TabularMenuAdapter (utf-8/latin-1 or openpyxl)"]
  Route -->|"JSON"| Json["JsonMenuAdapter (RestaurantMenu / PageExtractionResult)"]
  Tab --> MapCheck{"item_name unmapped or ambiguous headers?"}
  MapCheck -->|"Yes"| Review["Set status=needs_review + Persist mapping_previews"]
  Review --> Resume["Manager submits POST .../ingestion-jobs/{jid}/resume (column_mappings)"]
  Resume --> Claim
  MapCheck -->|"No"| Merge["PageMerger + Duplicate Detection + Ambiguity Flags"]
  Img --> Merge
  Pdf --> Merge
  Json --> Merge
  Merge --> Out{"mode == create_new or no draft?"}
  Out -->|"Yes"| NewRev["Persist Draft MenuRevision (status=completed)"]
  Out -->|"No"| CS["Generate MenuChangeSetRecord (status=completed)"]
```

---

## 5. Menu Correction, Change-Set Review & Approval

```mermaid
sequenceDiagram
  actor Manager
  participant UI as "/dashboard/review & /dashboard/menu"
  participant API as "FastAPI /change-sets & /operations"
  participant DB as "PostgreSQL"

  Manager->>UI: Open pending change set
  UI->>API: GET /api/v1/restaurants/{id}/menus/{mid}/change-sets
  Manager->>UI: Approve valid items / Resolve conflict (select_existing, create_distinct, reject)
  UI->>API: POST .../approve-all or .../changes/{cid}/resolve
  API->>DB: Lock menu_change_sets FOR UPDATE (409 if already applied)
  Manager->>UI: Preview Result -> Apply Approved Changes
  UI->>API: GET .../preview then POST .../apply
  API->>DB: Verify base_revision + base_content_hash -> Insert new Draft MenuRevision + Rebuild menu_item_index + AuditLog
  DB-->>UI: RevisionSummaryResponse (or 409 stale change set -> refresh)
```

---

## 6. Menu Publication & Background Embedding Sync

```mermaid
sequenceDiagram
  actor Manager
  participant UI as "/dashboard/revisions"
  participant API as "FastAPI /menus"
  participant DB as "PostgreSQL"
  participant BG as "BackgroundTasks / Worker"
  participant Emb as "Gemini Embeddings (gemini-embedding-001)"

  Manager->>UI: Click Approve & Publish Draft -> Confirm & Publish
  UI->>API: POST .../revisions/{rid}/review (if not yet reviewed)
  API->>DB: Persist new immutable reviewed revision (checks extraction_complete)
  UI->>API: POST .../revisions/{rid}/publish
  API->>DB: Lock menus FOR UPDATE -> Set current_published_revision_id + enqueue_embedding_sync_job + AuditLog
  API-->>UI: 200 MenuResponse (live customer menu updated atomically)
  API-)BG: run_embedding_sync_background (<=6 batches x 50)
  BG->>DB: Claim job (SKIP LOCKED, 90s lease) + Compute semantic fingerprints
  alt Missing or stale vectors
    BG->>Emb: embed_texts (batches of 50)
    Emb-->>BG: 3072-dim vectors
    BG->>DB: Re-check revision current -> Upsert menu_item_embeddings + Prune obsolete
  else Price/availability-only edit
    BG->>DB: 0 API calls -> Mark completed
  end
```

---

## 7. Customer QR Scanning (`?menu=` / `?t=` / `?table=`)

```mermaid
sequenceDiagram
  actor Diner
  participant PWA as "/m/[slug]"
  participant API as "FastAPI /api/v1/public"
  participant DB as "PostgreSQL"

  Diner->>PWA: Scan printed QR (/m/{slug}?t=tbl_xxx&menu=...)
  PWA->>API: GET /public/restaurants/{slug}/menu?menu_id=...
  PWA->>API: GET /public/restaurants/{slug}/tables/{public_code}
  API->>DB: Resolve active restaurant + published revision + table status
  DB-->>PWA: PublicMenuResponse + PublicTableResolutionResponse
  PWA->>PWA: Cache snapshot in localStorage + SW (NetworkFirst 4s)
  PWA->>API: POST /public/restaurants/{slug}/events (qr_landing + menu_view, tab UUID)
  Note over PWA: If table is inactive/archived/invalid, show amber warning and fall back to general menu
```

---

## 8. Customer Browsing & Filtering

```mermaid
flowchart TD
  Load["Published Menu Loaded (/m/[slug])"] --> Controls["Search, Category Chips, Dietary Pills (Veg/Non-Veg/Egg/Vegan/Jain/Unspecified), Budget Cap, Available Only"]
  Controls --> Filter["Client-Side Deterministic Filter (Zero Network Latency, Works Offline)"]
  Filter --> Render["Grouped Category Sections (content-visibility: auto, Light/Dark Theme)"]
  Render --> Empty{"0 Matches?"}
  Empty -->|"Yes"| Reset["Show Clear Filters Action"]
  Empty -->|"No"| Cards["Display Dish Cards (Pricing in Integer Minor Units)"]
```

---

## 9. Dish Selection, Variants / Add-ons / Combos & Shortlist

```mermaid
sequenceDiagram
  actor Diner
  participant Sheet as "DishDetailSheet.tsx"
  participant Short as "ShortlistSheet.tsx (localStorage)"
  participant Menu as "Published Menu Refresh"

  Diner->>Sheet: Tap dish card (keyed by item_id)
  Sheet->>Sheet: Select variant, combo components (min..max), add-on groups, quantity
  Sheet->>Sheet: Compute unit & total in integer minor units (unknown delta -> "+")
  Diner->>Short: Add to Shortlist (blocked if unavailable)
  Short->>Short: Key by itemId::variantId::sortedAddons::sortedCombos (scoped to slug:menuId)
  Menu-->>Short: On live menu refresh, reconcileShortlistWithMenu()
  Note over Short: Removes deleted options with amber alert, updates changed prices (old->new), flags newly unavailable dishes
```

---

## 10. Ask Palate Conversation (Lazy Session + Validated SSE)

```mermaid
sequenceDiagram
  actor Diner
  participant UI as "AskPalateView.tsx"
  participant API as "FastAPI /conversations"
  participant Svc as "ConversationalIntelligenceService"

  Note over UI: No session created on mount unless valid token exists in sessionStorage
  Diner->>UI: Submit first message (max 600 chars)
  UI->>API: POST /public/restaurants/{slug}/conversations (if no token)
  API-->>UI: 201 session_token (stored in sessionStorage only)
  UI->>API: POST .../conversations/messages/stream (X-Palate-Session-Token, client_request_id)
  API->>Svc: Execute full 10-stage RAG + Safety Validator
  API-->>UI: event: status ({"stage":"validated"})
  API-->>UI: event: validated_response (ConversationalTurnResponse JSON)
  API-->>UI: event: done
  UI->>UI: Render Recommendation / Comparison / Meal / Budget cards
```

*Recovery:* Network/`429`/`503`/Abort shows inline Retry reusing exact `client_request_id`. HTTP `410`/`404` clears expired session, creates a fresh session, and transparently retries. Offline mode disables composer with explicit banner.

---

## 11. Multi-Turn Preference Modification & Explicit Removal

```mermaid
flowchart TD
  Turn1["Turn 1: 'Veg under 300'"] --> State1["prefs = {dietary: [veg], budget_minor: 30000}"]
  State1 --> Turn2["Turn 2: 'No mushrooms, also spicy'"]
  Turn2 --> Merge["merge_turn_preferences(): Append exclusions & taste, keep dietary & budget"]
  Merge --> Turn3["Turn 3: Click 'Remove Budget' Chip"]
  Turn3 --> Remove["fastpath 'remove' + apply_explicit_removals() (0 LLM calls)"]
  Remove --> State3["Clears budget ONLY — Dietary & Allergy Safeguards Always Retained"]
```

---

## 12. Group Meal Recommendation & Optimizer Fallback

```mermaid
sequenceDiagram
  actor Diner
  participant UI as "AskPalateView.tsx"
  participant Svc as "service.py + optimizer.py"
  participant LLM as "Gemini / Groq"

  Diner->>UI: "Plan a meal for 3 under ₹900 (1 vegan, 2 veg)"
  UI->>Svc: Intent extraction -> action="meal_plan", group_size=3, budget_minor=90000
  Svc->>Svc: filter_eligible_items() (hard constraints per diner)
  Svc->>Svc: optimize_group_meal() (reserve headroom, 1 dish/diner + shared courses, max 8 items)
  Svc->>LLM: generate_structured(LLMRecommendationDraft)
  alt LLM succeeds
    LLM-->>Svc: Draft meal plan
  else ProviderUnavailableError (503/timeout)
    Svc->>Svc: Degrade to meal_optimizer_fallback using deterministic picks
  end
  Svc->>Svc: validate_and_ground_recommendations() + compose MealCombinationCard
  Svc-->>UI: Cards + "Add Entire Meal to Shortlist" button
```

---

## 13. AI Menu Studio Conversational Workflow

```mermaid
sequenceDiagram
  actor Manager
  participant UI as "/dashboard/studio"
  participant API as "FastAPI /studio"
  participant Engine as "studio/engine.py"
  participant DB as "PostgreSQL"

  Manager->>UI: Type instruction ("Increase all pizza prices by 10%")
  UI->>API: POST .../studio/sessions/{sid}/messages (RL: 20/min)
  API->>Engine: plan_studio_instruction() (Groq preferred, Gemini fallback)
  Engine->>Engine: compile_and_preview_studio_plan() + dry-run apply_manual_operations()
  Engine->>DB: Save pending_proposal on menu_studio_sessions (NO menu mutation)
  DB-->>UI: StudioSessionResponse with before/after diff preview card
  alt Manager clicks Approve & Apply
    UI->>API: POST .../proposals/{pid}/apply
    API->>DB: Verify base_revision_number (409 on conflict) -> apply_manual_updates() + AuditLog
    DB-->>UI: StudioApplyResponse (new_revision_number)
  else Manager clicks Reject
    UI->>API: POST .../proposals/{pid}/reject
    API->>DB: Clear pending_proposal (draft unchanged)
  end
```

---

## 14. Voice Dictation Workflow

```mermaid
sequenceDiagram
  actor Manager
  participant Mic as "VoiceDictationButton.tsx"
  participant API as "POST /api/v1/audio/transcribe"
  participant Groq as "Groq Whisper (whisper-large-v3-turbo)"

  Manager->>Mic: Click microphone icon -> Grant mic permission
  Mic->>Mic: MediaRecorder (webm/mp4/ogg) + AudioContext waveform + 60s max timer
  Manager->>Mic: Click Finish & transcribe
  Mic->>API: Multipart audio bytes (<=5 MB) + optional language (auto/en/hi/kn)
  API->>API: Verify JWT + >=1 RestaurantMembership + rate limit (30/min per user)
  API->>Groq: Forward in-memory bytes + menu vocabulary prompt (20s timeout)
  Groq-->>API: verbose_json transcript
  API-->>Mic: TranscriptionResponse (audio bytes discarded immediately — zero retention)
  Mic->>Mic: Append text to Studio composer (NEVER auto-submits)
```

---

## 15. Menu Revision & Non-Destructive Rollback

```mermaid
sequenceDiagram
  actor Manager
  participant UI as "/dashboard/revisions"
  participant API as "FastAPI /menus/{mid}/rollback"
  participant DB as "PostgreSQL"

  Manager->>UI: Inspect Revision Timeline -> Click Rollback Here on older reviewed revision
  UI->>API: POST /api/v1/restaurants/{id}/menus/{mid}/rollback (target_revision_id, publish=true)
  API->>DB: Lock menus FOR UPDATE -> Verify target reviewed
  API->>DB: Insert brand-new immutable MenuRevision cloning target snapshot (history preserved)
  API->>DB: Update current_published_revision_id + enqueue_embedding_sync_job + AuditLog (revision_rollback)
  DB-->>UI: RevisionSummaryResponse -> Refresh Draft & Live panels
```

---

## 16. Table QR Management & Privacy-Conscious Analytics Workflow

```mermaid
sequenceDiagram
  actor Manager
  actor Diner
  participant Tables as "/dashboard/tables & /qr"
  participant PWA as "/m/[slug]?t=tbl_xxx"
  participant API as "FastAPI /tables, /qr, /public, /analytics"
  participant DB as "PostgreSQL"

  Manager->>Tables: Bulk create Table 01..Table N
  Tables->>API: POST /api/v1/restaurants/{id}/tables/bulk
  API->>DB: Insert restaurant_tables with immutable public_code (tbl_<10 hex>)
  Manager->>Tables: Customize colors (contrast >=3.0:1) & export PNG/SVG/ZIP/PDF
  Tables->>API: POST .../qr/printable-pdf (RL: 20/min)
  API-->>Tables: A4 2x2 print-ready PDF table cards
  Diner->>PWA: Scan Table 01 QR
  PWA->>API: POST /public/restaurants/{slug}/events (qr_landing, menu_view, 15m dedup)
  API->>DB: Insert qr_visit_events (no PII, no cookies, no IP stored)
  Manager->>Tables: Open /dashboard/analytics (7/30/90 days)
  Tables->>API: GET /api/v1/restaurants/{id}/analytics/summary?days=30
  API->>DB: Aggregate visits, views, unique anonymous sessions, table & daily breakdown
  DB-->>Tables: Render KPIs, Orange/Yellow trend chart, attribution bars & disclaimer
```

---

## 17. Related Documentation
- [Master PRD](../PRD.md)
- [System Architecture](SYSTEM_ARCHITECTURE.md)
- [Database Architecture](DATABASE_ARCHITECTURE.md)
- [AI, Embedding & RAG Architecture](AI_AND_RAG_ARCHITECTURE.md)
