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

No implementation handoff recorded.
