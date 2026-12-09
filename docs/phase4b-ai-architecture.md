# Palate — Phase 4B Production Conversational AI Architecture

## 1. Overview

Phase 4B promotes **Architecture D (`adaptive_hybrid`)** from Phase 4A.1 into Palate's production FastAPI backend under `backend/app/services/intelligence/`, with **Architecture C (`hybrid`)** retained as a configurable alternative via `PALATE_AI_ARCHITECTURE`. Production code has zero runtime dependency on `experiments/`.

## 2. Module Separation (`backend/app/services/intelligence/`)

| Module | Responsibility |
| --- | --- |
| `schemas.py` | Typed contracts (`DinerProfile`, `DiningPreferences`, `ExtractedTurnIntent`, `LLMSelectionProposal`, `LLMRecommendationDraft`, `RecommendationCard`, `DishComparisonCard`, `MealCombinationCard`, `BudgetSummaryCard`, `IntelligenceTelemetry`, `ConversationalTurnResponse`). |
| `provider.py` | `IntelligenceProvider` protocol, `ProviderUnavailableError`, and `GeminiIntelligenceProvider` (bounded retries, SHA-256 disk cache in `.cache/intelligence`, `max_output_tokens`, `embed_texts`). |
| `context.py` | `merge_turn_preferences()` retaining group size, individual diners (`DinerProfile`), budget, exclusions, and allergens across turns, plus `replace_item` handling. |
| `retrieval.py` | `compute_semantic_fingerprint()` (excluding price and availability), `sync_menu_embeddings()` (PostgreSQL `menu_item_embeddings` upsert), `filter_eligible_items()`, `lexical_score()`, and `retrieve_candidates()` with graceful lexical fallback on `ProviderUnavailableError`. |
| `optimizer.py` | `optimize_group_meal()` assigning dishes to individual diners, covering mixed dietary restrictions, meal composition (`drinks`, etc.), budget headroom, and explicit `is_partial_match` reporting. |
| `validator.py` | Authoritative deterministic safety & pricing validation: valid published `item_id`s, variants, add-ons, combo min/max & duplicates, component-level dietary & allergen safety, individual diner dietary matching, explicit exclusions, strict-budget unknown-price rejection, availability checks, unsafe-claim scrubbing, and independent final audit. |
| `composer.py` | Waiter-style natural-language response composition (`compose_grounded_reply`) with factual lines derived strictly from validated records and unsafe-claim sanitization on LLM `waiter_note`. |
| `service.py` | `ConversationalIntelligenceService` orchestrating anonymous PostgreSQL sessions, prompt-injection prechecks, intent extraction, adaptive retrieval/optimization, active published revision recheck before returning, and bounded history persistence. |

## 3. PostgreSQL Persistence & Multi-Tenancy (`0003_phase4b_ai`)

- **`conversation_sessions`**: Stores opaque `session_token`, `restaurant_id`, `menu_id`, `published_revision_id`, `published_revision_number`, `table_number`, bounded `messages` (`MAX_SESSION_MESSAGES = 40`), structured `preferences` (`DiningPreferences`), `last_recommendations`, `status`, and `expires_at` (24h TTL).
- **`menu_item_embeddings`**: Caches dish-level vectors keyed by `(restaurant_id, menu_id, item_id)` with `content_fingerprint` and `embedding_model`. Price-only and availability-only updates do not alter `content_fingerprint` and therefore never trigger embedding regeneration.
- **Row-Level Security**: Enabled on both `conversation_sessions` and `menu_item_embeddings` in hosted Supabase PostgreSQL alongside all existing public tables.

## 4. Public Conversational API (`/api/v1/public/restaurants/{slug}/conversations`)

- `POST /{slug}/conversations` — Create anonymous customer session (optional `menu_id`, `table_number`).
- `GET /{slug}/conversations/{session_token}` — Retrieve session state and message history (`404` on cross-restaurant mismatch, `410` on expired/ended session).
- `POST /{slug}/conversations/{session_token}/messages` — Execute a conversational turn returning `ConversationalTurnResponse`.
- `POST /{slug}/conversations/{session_token}/messages/stream` — SSE endpoint (`event: validated_response` + `event: done`) emitting **only** deterministically validated responses, never unvalidated raw LLM streams.
- `DELETE /{slug}/conversations/{session_token}` — Reset (`end=false`) or end (`end=true`) the session.
- **Rate Limiting & Input Bounds**: IP + session sliding-window rate limiting (`PALATE_RATE_LIMIT_CHAT_PER_MIN`, default `30`), message length bounds (`1..600` chars), and prompt-injection prechecks.
