# Phase 4C Parallel Development

## Purpose

This document is the handoff ledger for isolated Phase 4C workstreams. It is
not a substitute for code review or tests. Do not store credentials, session
tokens, private menu data, customer messages, or other sensitive material here.

## Baseline

- Baseline commit: `32a24965d9bdfa12255e9e7fb630b00bad8b4003`
- Baseline phase: Phase 4B conversational AI, session management, and dish
  embeddings
- Shared coordination branch: `chore/phase4c-parallel-coordination`
- Remote policy: no push without explicit user approval
- Cost policy: do not enable billing, paid services, or paid resource tiers

## Ownership Matrix

| Area | Owner | Notes |
| --- | --- | --- |
| OpenAPI and backend contracts | Codex backend | Regenerate checked-in frontend contract after a compatible API change. |
| Conversation endpoints, session lifecycle, rate limiting, response headers | Codex backend | Preserve restaurant/menu isolation and no-store privacy protections. |
| API client, Ask Palate UI, response cards, shortlist UX, accessibility | Antigravity frontend | Consume generated contracts; do not hand-edit generated types. |
| PWA behavior, mobile layout, browser tests | Antigravity frontend | Do not cache private conversation traffic or responses. |
| Cross-branch integration and conflicts | User / designated integrator | Merge only after review and verification. |

## Handoff Template

Add an entry under the relevant workstream before requesting integration:

```md
### YYYY-MM-DD — short title
- Commit: `<SHA>`
- Changed: `<paths>`
- Contract impact: none | compatible change | coordinating change required
- Verified: `<commands and concise results>`
- Limitations: `<known gaps>`
- Integration notes: `<merge order, migrations, generated files, or follow-up>`
```

## Current Handoffs

### Backend

No implementation handoff recorded.

### Frontend

### 2026-12-09 — Phase 5B Customer Quality & Backend Coordination Notes
- Branch: `antigravity/phase5b-customer-quality`
- Backend coordination items discovered during live 273-item Cafe Stories testing:
  1. **`budget_minor` paise vs rupees extraction (`service.py` / `schemas.py`):** Live `gemini-2.5-flash` intent extraction returned `budget_minor: 100` for `"under ₹100"` and `800` for `"₹800"` (interpreting rupees instead of minor units/paise `10000` / `80000`), causing the UI chip to show `Budget ₹8 (total)` and zero dishes to match. Recommend clarifying `budget_minor` in `INTENT_SYSTEM_PROMPT` (or adding `budget_major` / `currency_unit` normalization in backend).
  2. **macOS `uv` Python TLS trust:** Backend `uvicorn` requires `SSL_CERT_FILE=$(.venv/bin/python -c "import certifi; print(certifi.where())")` for Gemini HTTPS calls.

### 2026-12-09 — Phase 4C Ask Palate Customer Frontend
- Commit: `pending-commit` (see `git log -1` on `antigravity/phase4c-frontend`)
- Changed:
  - `frontend/src/app/sw.ts`
  - `frontend/src/lib/customer/ask-palate-api.ts`
  - `frontend/src/components/customer/AskPalateCards.tsx`
  - `frontend/src/components/customer/AskPalateView.tsx`
  - `frontend/src/components/customer/ShortlistSheet.tsx`
  - `frontend/src/app/m/[slug]/page.tsx`
  - `frontend/tests/customer-pwa.spec.ts`
  - `frontend/tests/ask-palate-ui.spec.ts`
  - `docs/PHASE4C_PARALLEL.md`
  - `docs/DEVELOPMENT_LOG.md`
- Contract impact: compatible change / optional backend enhancement requested
  - Frontend currently consumes the checked-in `SendConversationMessageRequest` (`{ message }`) and passes `Idempotency-Key` header on `/messages/stream` and `/messages`.
  - Backend request: honor `Idempotency-Key` (or add optional `client_request_id?: string | null` to `SendConversationMessageRequest` and regenerate `api-types.ts`) so retried turns never duplicate user/assistant messages, and enforce `Cache-Control: no-store` + `Referrer-Policy: no-referrer` on all `/conversations` responses.
- Verified:
  - `cd frontend && npm run lint`: 0 errors (1 pre-existing `<img>` warning in `src/app/dashboard/qr/page.tsx`).
  - `cd frontend && npm run build`: passed (TypeScript strict check + Serwist `/sw.js` bundle).
  - `PLAYWRIGHT_BASE_URL=http://127.0.0.1:3009 npx playwright test tests/ask-palate-ui.spec.ts`: 1 passed (2.8s) against production `next start` with synthetic menu & SSE mocks.
- Limitations:
  - Full-stack Playwright tests (`customer-pwa.spec.ts`, `auth-and-onboarding.spec.ts`, `ingestion-and-review.spec.ts`, `menu-editor-and-publish.spec.ts`) require a running backend API + PostgreSQL instance and were not executed in this isolated frontend worktree.
  - Physical iPhone LAN preview (`make mobile-preview`) was not run from this worktree.
- Integration notes: Merge after `codex/phase4c-backend` contract updates (if `client_request_id` is added to OpenAPI, regenerate `api-types.ts` and optionally pass it in `ask-palate-api.ts`).
