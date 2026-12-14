# Phase 5D.1 release readiness

14 December 2026 · main baseline `0a1555fee1e4a87c73acbd768a993f1554b37965`

**NO-GO for staging.** The checkout started clean with 7.4 GiB free. The
release candidate still needs live database, provider and browser verification.

## Newly executed checks

| Check | Outcome |
| --- | --- |
| Focused runtime, privacy and budget pytest | 25 passed in 1.61 s |
| make test-integration after recovery fix | 71 passed, 4 skipped, 1 failed, 19 setup errors |
| make cloud-test | 4 failed. Supabase API and database hosts failed DNS resolution. |
| make ai-chat-smoke | PostgreSQL socket denied before a live turn |
| Complete Playwright suite | 5 failed at Chromium launch. macOS denied Mach port registration before navigation. |
| make mobile-preview | Stopped at db-check. Local checks on ports 5432, 8000 and 3000 returned permission errors. |

The public menu revision test failed and database fixtures could not run.
Concurrency, durable replay, tenant isolation, expiry and revision tests remain
unverified. A denied readiness probe cannot establish whether PostgreSQL is
running. The execution policy rejected escalation. No frontend source changed.
Phase 5D previously passed lint with one QR image warning and passed the
production build. Neither was rerun for this backend-only change.

## Production router with simulated dependencies

The local 273-item Cafe Stories snapshot was exercised through send_message
with in-memory persistence and a provider double. Each case ran 15 times.
The service made zero model calls and reported zero final validator violations
on the sampled deterministic cases. These timings exclude network and PostgreSQL.

| Case | Cards | Median ms | P95 ms |
| --- | ---: | ---: | ---: |
| Black Tea/Coffee compared with Masala Tea | 2 | 1.72 | 2.84 |
| Price | 1 | 2.26 | 2.85 |
| Availability | 1 | 2.23 | 2.32 |
| Remove budget | 0, acknowledgment | 0.93 | 1.15 |
| Dishes under ₹100 | 3 | 1.06 | 1.37 |

A separate continuous check cleared an existing ₹800 budget, verified the
three cards totaled at most ₹100 and returned two comparison cards. The
simulated complex allergy request failed safely with 503 and no cards.
The stream error lacked recovery instructions. JSON and stream now both
offer retry and menu browsing. Two new tests cover the header-based routes,
no-store, absence of recommendations and unchanged history.

**Live API latency is unmeasured.** Phase 5C reported 2.6–24.9 seconds.
No live speedup, conversational median or P95 can be inferred. Actual
provider failure handling and real-world meal coverage remain open.

## Embeddings and experimental evaluation

The local adaptive hybrid checkpoint contains 20 distinct attempted cases
and 19 successful cases out of 105. There are 86 pending or retryable cases.
Gemini DNS failed before quota inspection. No new provider requests or sync
batches were issued. Production vector coverage is unknown. The prior Phase
5D cached vectors belong to the experimental index. After checking free quota,
run one make ai-sync-embeddings worker, then make ai-eval-resume in bounded
passes. Verify checkpoint growth separately from the production router.

## Mobile preview

Fresh PNGs under .cache/mobile-preview use the detected Wi-Fi address.
These are intended destinations only. The services could not be reached.

- Customer http://192.168.137.93:3000/m/cafe-stories-dev
- Dashboard http://192.168.137.93:3000/login

Refresh with make mobile-preview after reconnecting. Confirm both URLs and
the API from the same network. Physical Safari acceptance is pending.

## Staging checklist

- [ ] Rerun all blocked checks in an authorized connected Mac session.
- [ ] Verify free Gemini quota, index completion, real six-turn quality,
      unknown allergen handling, provider recovery and actual API timings.
- [ ] Verify the iPhone journey, including reconnection and restored sessions.
- [ ] Confirm existing OCI tenancy, compartment, region, free shape capacity,
      IP, boot volume and egress allowances. Proposed sizing is 2 OCPUs,
      8 GB RAM and 50 GB boot storage. Validate ARM builds if applicable.
- [ ] Review VCN, subnet, internet gateway, routes, restricted admin access,
      security lists and network security groups. Only HTTPS and certificate
      challenges should be public. Keep application ports private.
- [ ] Confirm DNS, TLS, header forwarding, SSE buffering, URL redaction,
      secret injection, production auth and exact CORS origin.
- [ ] Verify Supabase identity, schema head 0004, RLS, pool limits, private
      storage and backup restoration. Rehearse rollback and monitor worker,
      database, latency, failures, token use and quota.
- [ ] Obtain GitHub review and explicit provisioning approval. No resources
      were created. See [Phase 6 plan](PHASE6_DEPLOYMENT_PLAN.md).

## Phase 5D.2 connected preflight

The clean checkout was at d14e0fb5edd1fc1ba8679dccb534f4175ed10807 with
6.3 GiB free. The execution environment denied connections to local ports
5432, 8000 and 3000. Gemini and Supabase DNS resolution failed before TLS.
Chromium failed at launch with macOS Mach port registration permission
error 1100. The automatic approval policy rejected the scoped PostgreSQL
probe because sandbox escalation is disabled.

**NO-GO for staging.** The preflight stop condition was reached. There
are no new connected regression results, API latencies, embedding counts
or verified mobile URLs. The public menu revision failure still needs an
isolated rerun against reachable PostgreSQL. Deployment templates and
connected staging verification remain pending.

## Connected failures follow-up at 5153347

**Staging NO-GO.** The user's macOS Terminal run verified local PostgreSQL,
both databases, schema head 0004_phase5a_requests and the public menu revision
regression. It reported 90 integration passes, one concurrent replay failure
and four skips. Hosted Supabase reported three passes and one failure during
signed URL creation after storage upload and download succeeded. Live Gemini
smoke returned 503 on the first turn. Next.js, FastAPI and ingestion started,
and the Cafe Stories seed contained 273 items. Physical iPhone and offline PWA
acceptance are pending.

The replay path returns the full stored turn, including original generation
telemetry. Replay timing and zero provider calls are logged separately.
The concurrency regression still requires equal JSON bodies, two
model calls for the original turn and exactly one user and one assistant
message. Conflict, revision and reset guards still apply.

New checks in Codex yielded seven focused passes. The full integration rerun
reported 71 passed, 4 skipped, 1 failed and 19 setup errors with PostgreSQL
blocked. The isolated hosted storage retry returned ConnectError even with
certifi. It did not establish that the original signing-stage reset repeats
in the connected Terminal. No storage retry or TLS override was added.

The certifi-backed Gemini metadata probe confirmed a configured key and model
gemini-2.5-flash, then failed with ConnectError before any upstream status.
This cannot diagnose the earlier connected 503. Provider logging now records
SDK status and exception types without upstream exception text. Retries use
the SDK status and cover 500 and 503, with at most two attempts. 429 is not
retried. The six-scenario runner now uses header credentials, measures elapsed
time through TestClient and avoids resubmitting failed prompts. Its output
includes real database and provider time in a connected session, while
excluding network hops to a separately running API server.

Codex could not verify reachability of 192.168.137.93:3000. Live latencies,
current production index coverage, benchmark resumption, full Playwright
and connected post-fix database results remain unverified.

## Gemini HTTP 400 follow-up

The user's connected macOS run passed the concurrent duplicate test, full
backend integration (91 passed, 4 skipped, 10 warnings in 4.99 s), and hosted
Supabase (4 passed, 5 warnings in 15 s), including private storage. The first
live smoke turn failed. At 333.88 ms the provider recorded upstream HTTP 400
ClientError with no cause. The API returned 503. The upstream reason was not
captured by that run.

Codex confirmed that installed google-genai 3.7.0 transforms both Pydantic
schemas locally. Ingestion uses a separate wire Pydantic model and no explicit
output-token limit. Intelligence uses 512 and 1024 output tokens respectively,
with a 4.5 s timeout. These differences do not establish an upstream defect.
The current execution environment failed SDK initialization because its SOCKS
proxy transport requires the missing socksio package. No probe reached Gemini.
The connected HTTP 400 cause remains unknown. No production provider fix or
live acceptance result is claimed.

Run the synthetic ladder in regular macOS Terminal:

```sh
cd /Users/surajnayak/palate
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
.venv/bin/python -m experiments.phase5d_gemini_probe
```

It reports plain text, simple JSON, intent and recommendation separately. It
prints recognized upstream fields, reason codes and message markers without
echoing raw provider error text or any live menu data. After success, run
make ai-chat-smoke and .venv/bin/python -m experiments.phase5a_six_scenarios.
Playwright, live recommendation safety and latency, quota and embeddings,
and physical iPhone acceptance remain pending. Staging remains NO-GO.
