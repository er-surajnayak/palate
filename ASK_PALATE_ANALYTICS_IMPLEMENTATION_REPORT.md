# Ask Palate Analytics & AI Telemetry — Implementation Report

**Date:** 2026-12-28
**Branch:** `feat/billing-offline-payments`

---

## 1. Architecture & Provider Reuse

- **Zero duplicate AI infrastructure:** Extracted `resolve_intelligence_provider(request)` in [provider.py](file:///e:/palate-person4/backend/app/services/intelligence/provider.py) and reused by both `conversations.py` and `analytics.py`.
- Zero new API key environment variables, zero new LLM clients, zero frontend secrets.
- Uses existing `GEMINI_API_KEY` / `GEMINI_MODEL` and `GROQ_API_KEY` / `GROQ_MODEL_NAME` settings only.

---

## 2. Telemetry Model & Privacy (`0012_analytics_ai_telemetry_and_bi.py`)

- Append-only table `ai_interaction_events` with PostgreSQL **RLS enabled** and CHECK constraints (non-negative tokens, embeddings, cost micros, latency).
- Captures: `restaurant_id`, `menu_id`, `session_id`, `order_id`, `event_type` (`conversation_turn`, `recommendation_served`, `recommendation_click`, `shortlist_add`, `order_conversion`, `unfulfilled_request`), `intent_category`, `scrubbed_query` (lowercased, emails → `[email]`, 6+ digit numbers → `[redacted]`, capped 240 chars), `recommended_item_ids`, `accepted_item_id`, `dietary_preferences`, `taste_preferences`, `unfulfilled_reason`, `model_name`, `prompt_tokens`, `completion_tokens`, `embedding_calls`, `estimated_cost_micros` (integer USD micro-dollars from real token counts only — returns `(0, False)` for unknown models rather than fabricating), and `latency_ms`.

---

## 3. Lifecycle Integration

- **Backend turns:** `ConversationalIntelligenceService.send_message` logs `conversation_turn` (and `unfulfilled_request` when zero cards returned on `clarification`/`refusal`) inside a safe non-blocking try/except.
- **Guest card clicks & shortlist adds:**
  - `POST /api/v1/public/restaurants/{slug}/conversations/events` (`X-Palate-Session-Token` required).
  - `AskPalateView.tsx` fires silent non-blocking `recommendation_click` and `shortlist_add` events.
- **Verified AI-assisted order conversion:**
  - `m/[slug]/page.tsx` reads existing `readStoredSessionToken(slug, menu_id)` and forwards `X-Palate-Session-Token` on `POST /orders`.
  - `orders.py` records `order_conversion` **only** when the session belongs to the same restaurant and at least one ordered `item_id` was actually in `conv.last_recommendations`.
- **Dashboard endpoint & UI:**
  - `GET /api/v1/restaurants/{restaurant_id}/analytics/ask-palate` (`MANAGER`+).
  - Dedicated `Ask Palate AI` tab inside `/dashboard/analytics` styled with **Marigold `#F2A93B`** strictly for AI accents.

---

## 4. Verification

- `tests/test_analytics_and_bi.py`: `test_scrub_query_removes_pii_and_normalizes` & `test_estimate_ai_cost_micros_deterministic_and_honest` **passed**.
- `frontend/tests/analytics-and-bi-ui.spec.ts` **passed**; `analytics-ask-palate-1440.png` visually inspected.
- **Pending external CI:** `test_postgres_integration_analytics_rls_and_rbac` (verifying RLS on `ai_interaction_events`) awaits CI Postgres 17.
