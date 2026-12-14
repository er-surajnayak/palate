# Phase 5D runtime and pilot assessment

14 December 2026 · main baseline `eea01f2` · local changes awaiting review

**Pilot acceptance remains open.** GitHub main and the clean starting checkout
matched by full SHA. CLI fetch was denied access to Git metadata. The GitHub
connector independently confirmed the remote SHA.

## Baseline and changes

The December 10 Phase 5C report recorded 2.6–24.9 s live responses, including
a 5.747 s embedding fallback and an HTTP 503. Most reported retrieval samples
were 2.61–28.02 ms. The service called Gemini sequentially for intent and
selection, and semantic search could synchronously embed the entire menu.
These are credible contributors. Historical traces cannot attribute each
second to a specific call, database operation or retry.

Phase 5D removes foreground dish indexing and routes narrow fact queries
through published menu records and the existing final validator. Exact
comparison bypasses intent extraction. Partial or spelling-based single
matches are explicitly identified as possible matches. Multiple matches
require clarification. Complex requests retain structured intent and
selection because a single-call alternative has no live quality evidence.
When generation fails after group optimization, validated optimizer picks
can be served. Missing diner assignments trigger a partial-coverage notice.
Complex intent failures can still return 503. No global breaker was enabled
without a measured outage pattern. The SDK timeout is 4.5 seconds per attempt,
with one application retry for transient server failures and none for 429.

Aggregate application logs record initial and revision read phases (including
snapshot parsing), intent, retrieval, generation, validation/composition,
attempts and token counts on completed turns. Provider logs record failures
and successful embedding duration. This is not SQL-only timing. No new live
stage durations, cold/warm Gemini measurements or billed token totals were
available.

## Local comparison

The same local 273-item menu snapshot, 15 repetitions per query, stub
persistence, scripted intent and empty model drafts were used before and
after routing. These are service CPU/wall times in milliseconds. No network
or PostgreSQL operations are included. The baseline model outputs cannot
estimate Gemini relevance. The optimized timings below are from the first
routing run, before subsequent recovery and telemetry refinements.

| Request | Calls before → after | Median before → after | P95 before → after | New cards |
| --- | --- | --- | --- | --- |
| Black Tea/Coffee vs Masala Tea | 1 → 0 | 1.39 → 1.60 | 2.19 → 2.87 | 2 |
| Masala Tea price | 2 → 0 | 3.58 → 2.15 | 3.93 → 2.42 | 1 |
| Masala Tea availability | 2 → 0 | 3.59 → 2.12 | 3.79 → 2.27 | 1 |
| Remove budget | 2 → 0 | 3.49 → 0.92 | 3.78 → 1.10 | 0, acknowledgement |
| Show dishes under ₹100 | 2 → 0 | 1.76 → 1.01 | 2.16 → 1.33 | 3 |

All five optimized cases used zero model tokens and reported zero final
validator violations. The sub-500 ms target is met only in this local harness.
The conversational median below 3 s and P95 below 6 s remain unverified.
The no-provider regression also verifies both comparison names and refusal
to fabricate a missing comparison target.

## Retrieval and quota

The existing Phase 4A level B cache matched 273 dish vectors of 3,072
dimensions and 13 query vectors by model and input cache key. Five queries
had ground-truth IDs. Across that subset, cosine ranking and lexical scoring
each averaged precision@5 of 0.32 and recall@5 of 1.00. This is a small
retrieval-only sample. It does not establish production index coverage,
conversational retention or end-to-end quality.

Phase 5C reported 20 attempted benchmark cases, 19 valid, and an embedding
quota limit of 100 RPM. Current Gemini DNS failed before a quota check.
No new bulk requests were issued. The live 105-case comparison remains
pending. After checking available free quota, run one sync worker using
`make ai-sync-embeddings`. Each transaction writes up to 40 missing or changed
items with 31 seconds between full batches. Restart after quota recovery.
The production index uses its own fingerprints. Run `make ai-eval-resume`
in bounded passes. The limit now counts pending attempts after resume filtering.
The historical runner evaluates experimental architectures, so use live
conversation tests separately for the production router.

## Verification and blockers

- 23 focused tests passed across Phase 5D runtime, Phase 5A privacy and budget.
  Production rejects legacy credential paths. Header preflight, access-log
  redaction, no-store failure responses and private provider-cache exclusion
  passed. Existing frontend GET, DELETE, JSON and SSE calls use the header.
  External proxy logs still require deployment verification.
- `make test-integration` yielded 69 passed, 4 skipped, 1 failed and 19 errors.
  Local sockets were denied. Replay, tenant isolation and concurrent live
  requests require a connected rerun. All four hosted tests failed.
  `make ai-chat-smoke` stopped at the database connection.
- Production build and TypeScript passed. ESLint reported one existing QR
  image warning. All five Playwright tests failed at Chromium launch. No
  new screenshots, complete live mobile journey or physical Safari results.
- QR PNGs regenerated for 192.168.137.93 on port 3000. Run `make mobile-preview`
  on the same LAN to start the services and refresh addresses. Reachability
  remains unverified. Disk preflight showed 8 GiB available.
- Review the local diff before approval. No production deployment, paid
  resources, commit or push occurred.
