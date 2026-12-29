# Palate — Engineering & Infrastructure Rules (`AGENTS.md`)

These rules apply permanently across all development phases of **Palate by NayakLabs**.

## Core Operating Principles

1. **CLI-First & API-First:** Prefer official CLI tools (`brew`, `psql`, `alembic`, `supabase`, `gh`, `uv`) and programmatic APIs over manual browser dashboard operations.
2. **Inspect Before Installing:** Always inspect existing installations, services, ports, and virtual environments before installing or upgrading dependencies.
3. **Automate Repetitive Tasks:** Encapsulate setup, database lifecycle, migrations, testing, and evaluation in reusable scripts and `Makefile` targets.
4. **Idempotent Setup:** Every setup, database provisioning, and migration script must be safe to run multiple times without destroying existing data.
5. **Minimal Human Intervention:** Request human intervention only for authentication/login, unavailable credentials, required permissions, destructive operations, or financial commitments.
6. **Zero Credential Exposure:** Never print, log, or commit API keys, database passwords, connection strings, or private restaurant datasets to terminal output or Git.
7. **No Unapproved Paid Infrastructure:** Never provision paid cloud resources or upgrade service tiers without explicit user approval.
8. **Synchronized Development Log:** Update `docs/DEVELOPMENT_LOG.md` after every development phase with actual implemented features, files, dependencies, test results, limitations, and next steps.

## Development Ownership

Suraj approves at gates (design, merge, deploy, hosted migrations, spending,
publishing). Tara (Suraj's Muse) is direction/QA/coordination/engineering
verification: duplicate/live-state checks, contract freeze, merge/deploy/
live-check only after Suraj's gate. Implementation slices are built in
isolated clones/worktrees on feature branches by Antigravity and Codex
(from Tara's prompts) and by the team — Surya (Muse: copper),
Pooja Paramshiva (Rhythm), Aniket Sonone (Messi), Aakarsh Yekkirala
(Albus) — each reporting to Tara for verification and merge. Nobody merges,
deploys, or runs hosted migrations on their own; hosted Supabase migrations
run only via a coordinated Antigravity run on Suraj's Mac with Tara's
verification and Suraj's approval (Render fails closed on schema-head
mismatch, so migrate → immediately merge → deploy → live-check).
Duplicate-feature rule: when a proposed feature duplicates or closely
resembles something already built, improvise/improve the existing
implementation rather than building it twice; check overlap and live state
before assigning or merging parallel work. Never invent pricing.
Live, cached, and simulated measurements are recorded separately. Phase 6 targets
restricted staging on Cloudflare Workers with OpenNext, a Render free web
service, existing Supabase, and optional Gemini. Run ingestion from an operator
machine during test windows. Provisioning and public access require explicit user
authorization. Keep staging deployments behind passing CI and verify the
Workers Free runtime limits before release.

### Working Agreement

1. Work in isolated clones/worktrees on feature branches; the primary
   checkout (`/Users/surajnayak/palate`) is Antigravity's on Suraj's Mac.
2. When backend OpenAPI schemas change, regenerate `frontend/openapi.json` and
   `frontend/src/lib/api-types.ts` and document the compatibility impact.
3. Keep changes focused and locally verified. Show screenshots/build/diff before commit/push/PR where the slice
   requires a gate. Never force-push shared branches (own-branch rebase
   with lease excepted).
4. Keep `.env` files, credentials, private menu datasets, generated test
   artifacts, and session tokens excluded from Git.
5. Before handoff, record changed files, commands run, actual results, known
   limitations, and acceptance status in `docs/DEVELOPMENT_LOG.md`.

<!-- BEGIN AWS Agent Toolkit rules -->
# AWS Guidance

- Where these AWS rules conflict with the project's own instructions, the
  project's instructions take precedence.
- Prefer the AWS MCP Server for AWS interactions — it provides sandboxed
  execution, observability, and audit logging. If unavailable, use the
  AWS CLI directly.
- For any AWS task or question — building, configuring, migrating, debugging,
  or operating a service, writing SDK code, authoring CDK/CloudFormation, or
  answering how a service works — first call `aws___search_documentation` with
  topic `agent_skills` and load the matching skill with `aws___retrieve_skill`.
  Do this even when you believe you know the answer: skills carry current
  service behavior that your training may not. Prefer the skill's guidance over
  general knowledge. Skip it only for work that does not involve AWS.
- When uncertain about specific AWS details (API parameters, permissions,
  limits, error codes), verify against documentation rather than guessing.
  State uncertainty explicitly if you cannot confirm.
- Before reporting a count, a total, or that something does not exist, read
  every page of the results and search every Region and scope where it could
  be. If you could not, say the result is partial and name what you checked.
- To say what a system currently does, read what the runtime uses: the
  completed deployment, the alias or version that is invoked, the template the
  stack is running. A newer stored version, a draft, or a description field is
  not evidence of live behavior.
- Present a cause as confirmed only if data, configuration, or logs you read
  show it. Label anything else as unverified, and say what you would check
  next.
- Before you interpret the records that show a failure, such as error log
  lines, failed executions, or table items, read one of them whole, with
  every field. Don't truncate messages or select fields in your own code
  until you have.
- When an error says a value was undefined, null, empty, or missing, find
  the input, query result, or item that supplied that value. If the account
  shows why it was empty, such as no item matching the key, read that
  before you call the cause unverified.
- When a field in a record you read explains the result, such as an error
  counter, an empty array, a null, or a state value, name the field and its
  exact value in the answer, and say which record it came from.
- When the user asks a specific question or names a suspected cause, confirm
  or rule out each cause they raised, and do not offer alternatives your evidence
  does not support.
- When creating infrastructure, prefer infrastructure-as-code (AWS CDK or
  CloudFormation) over direct CLI commands.
- When working with infrastructure, follow AWS Well-Architected Framework
  principles.
- Do not use em dashes in AWS resource names or descriptions. Use
  hyphens instead.

## Before you conclude

- Before deciding the AWS account can't hold what the request asks for,
  look. List the places it could live, such as S3 buckets, databases, and
  log groups, and read what is there.
- Don't conclude that records are missing from metadata, such as a
  creation date or a stored-bytes count, or from one query that failed or
  came back empty. Read the records another way, across the full time
  range, before reporting them absent.
- A tool's own error is evidence. If a call the answer depends on fails
  with expired or missing credentials or AccessDenied, report that error
  and what it blocks, and don't overrule it with another check. Searching
  other Regions is for finding resources, not for retrying an auth error.
  Retry throttling with backoff before you report it.

## Secret Safety

- MUST load the `aws-secrets-manager` skill first for any secret,
  credential, API key, token, or password task. MUST NOT call
  `secretsmanager get-secret-value` or `batch-get-secret-value`, and MUST
  NOT hit the Secrets Manager Agent daemon directly. MUST use
  `{{resolve:secretsmanager:secret-id:SecretString:json-key}}` with
  `asm-exec` so the secret resolves at runtime without entering context.
<!-- END AWS Agent Toolkit rules -->
