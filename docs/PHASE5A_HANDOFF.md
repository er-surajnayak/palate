# Phase 5A handoff — in progress

Date: 2026-12-10. Branch: `codex/phase5a-completion`; baseline `38d8867`.

## Progress

Latest follow-up: added persistent replay records with session-scoped unique
request IDs, payload hashes, menu-revision conflict checks, row-lock based
serialization and session-reset cleanup. Added conversation log redaction,
private cache protection and 500 response no-store handling. Added limited
English number-word and INR/USD/EUR/GBP/JPY minor-unit parsing, plus additional
preference safety and comparison handling. Work is uncommitted and incomplete.
Migration `0004_phase5a_requests` was applied to local development and test
databases only; it has not been applied to hosted Supabase. The API's public
request/response schema has not changed.

Six-scenario evaluations: across independent runs all six were attempted;
turns 2–4 returned clarifications, while 1, 5 and 6 returned cards. Some earlier
attempts stopped on provider 503. A continuous run completed all six, with
card counts 1/2/2/2/0/0 and validator-reported final violations zero; latencies
were 2938/6524/3409/3752/2646/2470 ms. The last two clarifications require
product review. Neither exact dish name in the comparison prompt exists in the
current published menu; no unsupported dish should be invented. These live
results precede the final currency and preference edits and are not acceptance
proof. Detailed private reports remain under ignored `.cache/`.

Local backend/PostgreSQL suite after the access-log filter: 76 passed, 4 hosted
tests skipped. Focused privacy and money tests: 12 passed.
Hosted existing-schema suite: 4 passed; it does not test the new migration.
A single synthetic embedding request hit a provider quota/rate limit. No Cafe
Stories embeddings were present in the local database. Live semantic retrieval,
embedding synchronization and the remaining quota-limited benchmark cannot be
verified until the provider quota permits; no bulk calls were attempted.

2026-12-10 follow-up: clarification requests now return a clarification;
comparison turns ignore an earlier budget while keeping stored preferences;
the conversation provider no longer reads or writes its disk response cache.
Previously created cache files were not removed. These changes remain
uncommitted and require focused regression and security review.

Corrected the budget normalizer call order and extended numeric INR budget
recognition to some omitted model budgets, decimals, ranges, and per-person
requests. Added narrowly scoped preference removals and preserved dietary and
allergy restrictions on topic resets. Changes are uncommitted and incomplete.

## Verification

- Follow-up local backend/PostgreSQL suite: 68 passed, 4 hosted tests skipped.
- Live Gemini 2.5 Flash, existing four-turn Cafe Stories smoke command: four
  turns completed, card counts 1/2/2/2, reported final violations 0, SSE
  verified. The ₹800 budget was represented as 80000 minor units and retained
  for subsequent turns. Latencies 16034.67/16495.04/3875.19/7587.12 ms;
  input tokens 2395/2127/3714/5505 and output tokens 529/464/526/548. These
  are not the six-scenario independent and continuous acceptance evaluations;
  relevance and safety require independent review. The detailed private report
  is in ignored `.cache/phase5a-live-evaluation.json`.

- Backend suite with local PostgreSQL: 67 passed, 4 hosted tests skipped,
  before the final topic-reset change.
- Hosted Supabase suite: 4 passed using existing configuration and temporary
  test resources.
- Focused monetary/context tests after the topic-reset change: 6 passed.
- The six Cafe Stories scenarios, benchmarks and dedicated concurrency/privacy
  verification remain unrun.

## Outstanding work and risks

- Monetary parsing supports a bounded set of forms and currencies; it is not a
  complete natural-language money parser and needs broader adversarial coverage.
- Preference operations and topic transitions remain incomplete; comparison
  scoping needs dedicated integration tests and review.
- Durable replay and conflict handling have local tests, but need further
  production review, including race conditions around concurrent menu updates.
- Session token exposure, error caching, expiry and tenant isolation need
  dedicated verification and hardening where appropriate.
- Repeat the six scenarios against the final code and independently review
  relevance and safety; verify semantic retrieval and embedding lifecycle once
  quota returns, and resume the benchmark. Verify access logs outside Uvicorn;
  proxy infrastructure may still log token-bearing URLs.

No push, merge to main, or paid infrastructure was performed.
