# Palate — AI, Embedding & RAG Architecture

> **Baseline Provenance:** Verified directly against `backend/app/core/config.py`, `backend/app/providers/gemini_client.py`, `backend/app/services/intelligence/*.py`, `backend/app/services/studio/engine.py`, `backend/app/services/speech/stt_provider.py`, and upstream `origin/main` commits `3a0798b` and `67717d5`.

---

## 1. AI Provider Abstraction & Task Matrix

### 1.1 Provider Classes & Configuration Defaults
| Class | File | Default Model | Timeout | Retries | Disk Cache |
|---|---|---|---|---|---|
| `GeminiMenuExtractor` | `providers/gemini_client.py` | `gemini-2.5-flash` (`GEMINI_MODEL`, prompt `v3`, temp `0.1`) | SDK default | Up to `PALATE_MAX_RETRIES` (`3`), backoff `2s, 4s` on `429/5xx/RESOURCE_EXHAUSTED` | `ExtractionCache` keyed by SHA-256(`v2:model:prompt:image`) |
| `GeminiIntelligenceProvider` | `services/intelligence/provider.py` | `gemini-2.5-flash` / `gemini-embedding-001` (temp `0.1`) | `4.5s` (`HttpOptions(timeout=4500)`) | Clamped `1..2`, `0.2s` retry on `500/503` only | Private turns (`4b_intent`, `4b_waiter_*`) **never cached**; `studio` cached if Gemini runs Studio |
| `GroqIntelligenceProvider` | `services/intelligence/provider.py` | `openai/gpt-oss-20b` (`GROQ_MODEL_NAME`, JSON mode, temp `0.1`) | `12.0s` (`httpx`) | Clamped `1..2`, `0.35s * attempt` on `429/502/503/504` | Never disk-cached |
| `GroqWhisperProvider` | `services/speech/stt_provider.py` | `whisper-large-v3-turbo` (hardcoded default) | `20.0s` (`httpx`) | `0` (no retries) | Zero retention (in-memory only) |

> **Configuration Note:** `embedding_model` (`"gemini-embedding-001"`) and Whisper `model_name` (`"whisper-large-v3-turbo"`) are hardcoded defaults in code (no env vars exist in `Settings`).

### 1.2 Provider-to-Task Routing Matrix (Local Branch vs. `origin/main`)
| Task | Local Branch (`d092810`) | Upstream `origin/main` (`67717d5`) | Fallback When Unavailable |
|---|---|---|---|
| **Customer Ask Palate Chat** (`conversations.py:_get_provider`) | Groq if `GROQ_API_KEY` set, else Gemini | **Gemini** if `GEMINI_API_KEY` set, else Groq *(commit `67717d5`)* | Deterministic fastpaths still succeed; LLM turns return HTTP `503` |
| **AI Menu Studio Planning** (`studio.py:_get_studio_provider`) | Groq if `GROQ_API_KEY` set, else Gemini | **Groq** if `GROQ_API_KEY` set, else Gemini | HTTP `503` (note caveat below) |
| **Dish & Query Embeddings** | Gemini (`gemini-embedding-001`) | Gemini (`gemini-embedding-001`) | Lexical retrieval fallback (`lexical_index_pending` / `lexical_fallback_on_emb_error`) |
| **Multimodal Menu Extraction** | Gemini (`gemini-2.5-flash`) | Gemini (`gemini-2.5-flash`) | CSV/XLSX/digital PDF/JSON run deterministically without Gemini |
| **Voice Dictation STT** | Groq Whisper (`whisper-large-v3-turbo`) | Groq Whisper (`whisper-large-v3-turbo`) | HTTP `503` |

> **Known Provider-Sharing Caveat (`studio.py:104`):** `_get_studio_provider` checks `getattr(request.app.state, "intelligence_provider", None)` before instantiating Groq. On `origin/main` (`67717d5`), if a customer chat request warms `app.state.intelligence_provider` with Gemini first, Studio will reuse that cached Gemini instance instead of Groq.

---

## 2. Dish-Level Embedding Architecture

### 2.1 Why Dish-Level Vectors (Not Arbitrary PDF Chunking)
Restaurant menus are **structured domain records** (categories, items, variants, add-ons, combos, dietary tags, allergens, prices), not unstructured prose documents. Chunking rendered PDF text destroys parent/child relationships between dishes and modifiers, blurs dietary flags across neighboring items, and mixes prices across rows. Palate therefore computes **one semantic vector per active menu item**, persisted alongside a SHA-256 content fingerprint in PostgreSQL (`menu_item_embeddings`).

### 2.2 Model, Dimensions & Semantic Fingerprint
- **Model:** `gemini-embedding-001` (no `output_dimensionality` override; native **3072-dim** float arrays stored in JSONB, batched at `50` texts per API call).
- **Input & Fingerprint (`retrieval.py:compute_semantic_fingerprint`):**
  ```text
  semantic_text = " | ".join([
    normalised_name or original_name,
    category.original_name,
    subcategory.original_name (optional),
    dietary_type.value,
    description (optional),
    ", ".join(ingredients),
  ])
  content_fingerprint = sha256(semantic_text.encode("utf-8")).hexdigest()
  ```
- **Excluded Fields (Confirmed in Source):** `base_price`, `price_variants`, `availability`, `allergen_info`, `addon_groups`, `combo_components`, `is_combo`, `portion_size`, `preparation_variants`, `source`, and `extraction_confidence`.
- **Zero-Cost Price & Availability Edits:** Updating a dish's price or marking it unavailable **does NOT change `content_fingerprint` and does NOT trigger external embedding API calls** — both `sync_menu_embeddings` and `enqueue_embedding_sync_job` detect zero missing/stale items and exit immediately. Archived items (`is_archived=True`) are excluded and pruned as `obsolete_item_ids`.

### 2.3 Synchronization, Retry, Stale Protection & Coverage

```mermaid
flowchart TD
  Pub["Menu Revision Published / Rollback / Availability Publish"] --> Enq["enqueue_embedding_sync_job (Supersede Older Queued Jobs)"]
  Man["Manual POST .../embedding-sync (Manager)"] --> Enq
  Chat["Customer Chat Lazy Recovery (BackgroundTasks)"] --> Enq
  Enq --> FP["Compute Semantic Fingerprints (Active Non-Archived Items)"]
  FP --> Diff{"Missing or Stale Vectors?"}
  Diff -->|"No (e.g., Price/Availability-Only Edit)"| Done["No API Call — Mark Synced"]
  Diff -->|"Yes"| Q["Insert embedding_sync_jobs (Partial Unique Dedupe, status=queued)"]
  Q --> Claim["Worker / BackgroundTask: FOR UPDATE SKIP LOCKED (90s Lease)"]
  Claim --> RevCheck{"current_published_revision_id == job.revision_id?"}
  RevCheck -->|"No"| Stale["Fail Job: stale_revision / superseded"]
  RevCheck -->|"Yes"| Emb["Generate Embeddings (gemini-embedding-001, Batch Size 50)"]
  Emb -->|"Transient Error"| Retry{"attempt_count < 4?"}
  Retry -->|"Yes"| Backoff["Requeue: min(120s, 15s * 2^(attempt-1))"]
  Retry -->|"No / Config Error"| Failed["Mark Job Failed + Record last_error"]
  Emb -->|"Success"| MidCheck{"Revision Still Current?"}
  MidCheck -->|"No"| Stale2["Discard Vectors: stale_revision_during_sync"]
  MidCheck -->|"Yes"| Persist["Upsert menu_item_embeddings + Prune Obsolete Vectors"]
  Persist --> Cov["Update Coverage Counts, latency_ms & Job Status"]
```

- **Read-Only Live Retrieval:** Customer queries call `sync_menu_embeddings(..., batch_limit=0)` so Ask Palate **never blocks** on generating dish embeddings.
- **Background Invocation Cap:** `run_embedding_sync_background` processes up to `6` batches (`300` items) per FastAPI `BackgroundTasks` invocation; larger menus requeue seamlessly for the worker loop (`ingestion_worker.py` polls 1 batch of `50` whenever no `IngestionJob` is pending).
- **Observability:** `GET /api/v1/restaurants/{restaurant_id}/menus/{menu_id}/embedding-status` (`STAFF+`) returns `embedding_model`, `dimensions`, `total_eligible`, `valid_embeddings`, `missing_embeddings`, `stale_embeddings`, `pending_jobs`, `failed_jobs`, `last_synced_at`, `last_job_status`, `last_error`, and `last_latency_ms`.

---

## 3. Production RAG Pipeline (`services/intelligence/service.py`)

### 3.1 Exact Code-Verified Execution Order
> **Production vs. Experimental:** Only `adaptive_hybrid` runs in production (`PALATE_AI_ARCHITECTURE=adaptive_hybrid`). The `experiments/phase4a/` harness (`full_context`, `structured`, `hybrid`, `adaptive_hybrid`) is strictly offline benchmarking.

```mermaid
flowchart TD
  Q["Customer Query (message <= 600 chars, optional client_request_id)"] --> Lock["1. Lock conversation_sessions (FOR UPDATE) + Resolve Active Published Revision"]
  Lock --> Replay["2. Check conversation_requests Replay (payload_hash + revision_id -> 409 on drift)"]
  Replay --> Inj["3. Prompt Injection Regex Precheck (4 patterns -> refusal)"]
  Inj --> FP{"4. Deterministic Fastpath (fastpath.py, adaptive_hybrid only)"}
  FP -->|"remove / compare / budget / category / lookup / possible_match / ambiguous"| Pre["Skip LLM Intent Call"]
  FP -->|"No Match (incl. 3a0798b browse/list bypass)"| Intent["5. LLM Intent Extraction + normalize_explicit_inr_budget"]
  Intent --> Clarify{"Injection or Needs Clarification?"}
  Clarify -->|"Yes"| EarlyOut["Return Refusal / Clarification Turn"]
  Clarify -->|"No"| Merge["6. Merge Multi-Turn DiningPreferences + Apply Explicit Removals"]
  Pre --> Merge
  Merge --> Hard["7. Hard Constraint Filtering (Archived, Availability, Dietary, Exclusions, 12 Allergen Families + Unknown Exclusion, Minor-Unit Budget)"]
  Hard --> Route{"Candidate Strategy"}
  Route -->|"direct / exact_compare"| DirectC["Deterministic Picks (<=3 or Exact 2-Item Compare)"]
  Route -->|"meal_plan or group+budget"| Opt["Group Meal Optimizer (max 8 items, reserve headroom per diner)"]
  Route -->|"default"| Hyb["Adaptive Hybrid Retrieval (Lexical + Conditional 0.65*Cos + 0.35*LexRank, Top 15)"]
  DirectC --> Gen{"8. LLM Bypass or Generate Draft?"}
  Opt --> Gen
  Hyb --> Gen
  Gen -->|"LLM Error + Optimizer Picks"| OptFB["meal_optimizer_fallback"]
  Gen -->|"Validated / Draft Ready"| Recheck["9. Re-verify Published Revision (409 if changed mid-flight)"]
  OptFB --> Recheck
  Recheck --> Val["Deterministic Safety Validator (IDs, Prices in Minor Units, Allergen Claims, Budget Greedy Repair, final_violations Audit)"]
  Val --> Comp["Compose Grounded Cards & Reply Text"]
  Comp --> Persist["10. Persist Session (max 40 msgs) + Replay Record -> Return JSON or 3-Event Validated SSE"]
  Persist --> Lazy["Schedule Lazy Embedding Recovery (BackgroundTasks)"]
```

### 3.2 Multi-Turn Request Sequence Diagram

```mermaid
sequenceDiagram
  autonumber
  actor Diner
  participant PWA as "AskPalateView (/m/[slug])"
  participant API as "FastAPI /conversations"
  participant Svc as "ConversationalIntelligenceService"
  participant DB as "PostgreSQL 17"
  participant LLM as "Gemini / Groq Provider"

  Diner->>PWA: Send query ("Veg under 300 for 2")
  PWA->>API: POST /conversations/messages/stream (X-Palate-Session-Token, client_request_id)
  API->>Svc: send_message(message, client_request_id)
  Svc->>DB: SELECT conversation_sessions FOR UPDATE + Resolve Published Revision
  Svc->>DB: Check conversation_requests (idempotency replay)
  Svc->>Svc: Prompt injection precheck + fastpath.route()
  alt Fastpath miss
    Svc->>LLM: generate_structured(ExtractedTurnIntent, 4b_intent [no disk cache])
    LLM-->>Svc: Structured intent
  end
  Svc->>Svc: normalize_explicit_inr_budget() + merge_turn_preferences()
  Svc->>Svc: filter_eligible_items() (hard constraints BEFORE scoring)
  alt Semantic trigger met and vectors cached
    Svc->>LLM: embed_texts([query]) (read-only dish vectors)
    LLM-->>Svc: Query vector
  end
  Svc->>LLM: generate_structured(LLMRecommendationDraft, 4b_waiter_* [no disk cache])
  LLM-->>Svc: Proposed item IDs & selections
  Svc->>DB: Re-verify current_published_revision_id unchanged
  Svc->>Svc: validate_and_ground_recommendations() + compose_grounded_reply()
  Svc->>DB: Save messages (cap 40) + preferences + conversation_requests
  API-->>PWA: SSE event: status (validated)
  API-->>PWA: SSE event: validated_response (ConversationalTurnResponse JSON)
  API-->>PWA: SSE event: done
  API-)DB: BackgroundTasks lazy embedding sync check
```

### 3.3 Key Technical Rules & Precedence
1. **Hard Constraint Precedence:** Dietary restrictions, allergens (including **strict exclusion of `allergen_info.status == "unknown"`** whenever `allergens_to_avoid` is non-empty, across 12 canonical `_ALLERGEN_FAMILIES`), exclusions, availability (`UNAVAILABLE` always excluded; `UNKNOWN` excluded when `require_confirmed_available=True`), and minor-unit budgets (`multiplier=1` for `JPY`, `100` for others) are applied **before** lexical/semantic scoring and **cannot be overridden** by cosine similarity or LLM output.
2. **All 7 Deterministic Fastpaths (`fastpath.py`):** (1) `remove`, (2) `compare`, *(guard: skip remaining if `group_size > 1`)*, (3) `budget`, (4) `category`, (5) `lookup` (single exact match), (6) `possible_match` (fuzzy ratio `>= 86`, length `>= 5`), (7) `ambiguous` *(with `origin/main` `3a0798b` bypassing browse/list queries containing `" all "`, `" items "`, `" dishes "`, `" options "` to hybrid RAG)*.
3. **Adaptive Hybrid Formula (`retrieval.py`):**
   - Lexical tokens score `+3.0` (name), `+2.5` (category/subcategory), `+1.5` (description/ingredients), or `+1.8 * (ratio/100)` (fuzzy `>= 78` for tokens `>= 4` chars).
   - Semantic retrieval triggers when `architecture == "hybrid"` OR (`adaptive_hybrid` AND `(taste_preferences non-empty OR max_lex < 2.5 OR len(lex_top) < min(3, len(eligible)))`).
   - Combined score: `0.65 * cosine_similarity + 0.35 * max(0.0, 1.0 - rank * 0.05)` (`top_k = 15`).
4. **Deterministic Safety Validator (`validator.py`):** Rejects `invented_dish`, `invalid_quantity`, `unavailable_dish`, `dietary_violation`, `exclusion_violation`, `unknown_allergen_risk`, `allergen_violation`, invalid/missing/duplicate variants, add-ons, and combo options, and unknown prices under an active budget. Strips unsafe allergen claims (`peanut-free`, `gluten-free`, `100% safe`, etc.), recomputes all prices deterministically in integer minor units, greedily trims over-budget recommendations, and executes an independent `final_violations` audit.
5. **Validated-Only SSE:** `/messages/stream` completes validation before streaming — emitting `status` (`validated`), `validated_response`, and `done`. Raw unvalidated LLM tokens are **never** streamed to diners.
6. **Recovery Modes:** Provider outage degrades `meal_optimizer` turns to `meal_optimizer_fallback` (other LLM turns return `503`); embedding outage falls back to lexical ranking; stale/expired sessions return `410`/`404` triggering transparent session reset in the frontend; mid-flight menu publish returns `409`.

---

## 4. AI Menu Studio Architecture (`services/studio/engine.py`)

- **Access & Persistence:** Requires `MANAGER+` role; sessions stored in `menu_studio_sessions` scoped to `(restaurant_id, user_id, status='active')`.
- **10 Supported `StudioIntentOp` Actions:** `create_item`, `update_price`, `bulk_price_adjust` (percent/amount delta across category/name filter), `change_availability`, `rename_item`, `move_category`, `edit_variants`, `update_details`, `archive_item`, `restore_item`.
- **Safe Two-Phase Workflow:** LLM outputs `StudioOperationPlan` (currency symbols stripped, null lists coerced) → deterministic compiler builds typed `ManualUpdateOp` list + `StudioDiffItem` before/after preview → dry-run executes `apply_manual_operations` in memory → stored as `pending_proposal` (no DB menu mutation yet) → owner clicks **Approve & Apply** (enforces optimistic `base_revision_number` concurrency `409`, logs `studio_proposal_applied`) or **Reject**.
- **Allergen Safety:** `create_item` defaults missing allergens strictly to `AllergenStatus.UNKNOWN` (never `none_declared`); `update_details` leaves existing allergen info untouched unless explicitly provided.
- **File Ingestion via Studio (`POST .../studio/sessions/{id}/ingest`):** Supports `create_new`, `merge_update`, and `full_replacement`. Runs inline via `IngestionJobWorker.process_job` for non-vision files or when `GEMINI_API_KEY` is configured; otherwise queues asynchronously.

---

## 5. Voice / Speech Transcription Architecture (`services/speech/stt_provider.py`, `routers/audio.py`)

- **Endpoint:** `POST /api/v1/audio/transcribe` (requires Bearer JWT + at least one `RestaurantMembership`; rate-limited `30/min` per `user_id`).
- **Model & Limits:** Groq `whisper-large-v3-turbo` (`response_format="verbose_json"`, `20s` timeout, `0` retries). Supports `.webm`, `.mp4`, `.m4a`, `.ogg`, `.opus`, `.wav`, `.mp3`, `.mpeg` up to **5 MB** (`413` if exceeded, chunked streaming read).
- **Language & Biasing:** Optional `language` form field (`auto` omits explicit code so Whisper detects automatically); menu-domain prompt biases recognition toward Indian dish names and rupee pricing.
- **Privacy & Zero Retention:** Audio bytes live strictly in memory during the request, are forwarded directly to Groq, and are immediately discarded — zero disk, object storage, or DB persistence.

---

## 6. Related Documentation
- [Master PRD](../PRD.md)
- [System Architecture](SYSTEM_ARCHITECTURE.md)
- [Database Architecture](DATABASE_ARCHITECTURE.md)
- [User Flows](USER_FLOWS.md)
