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

## Parallel Development Coordination

Phase 4C uses isolated Git worktrees. The shared integration base is
`chore/phase4c-parallel-coordination`; do not work directly in another agent's
worktree or move its branch.

| Workstream | Branch | Worktree | Ownership |
| --- | --- | --- | --- |
| Backend | `codex/phase4c-backend` | `/Users/surajnayak/palate-phase4c-backend` | Conversation API hardening, session/concurrency protection, privacy/cache headers, backend tests, API contract updates |
| Frontend | `antigravity/phase4c-frontend` | `/Users/surajnayak/palate-phase4c-frontend` | Ask Palate experience, typed response cards, shortlist/menu interaction, PWA/mobile UX, frontend tests |
| Integration | `chore/phase4c-parallel-coordination` | `/Users/surajnayak/palate-phase4c-coordination` | Shared rules, conflict resolution, contract review, and final integration only |

### Working Agreement

1. Start from the assigned worktree and branch. Before editing a shared contract,
   inspect the current generated and source contracts and record the intended
   change in `docs/PHASE4C_PARALLEL.md`.
2. The backend owns OpenAPI/schema changes. It must regenerate the checked-in
   frontend contract when the API changes and document the compatibility impact.
   The frontend consumes that contract and must not hand-edit generated types.
3. Keep changes within ownership boundaries. If a change crosses them, stop at
   the boundary and leave a concise handoff note in `docs/PHASE4C_PARALLEL.md`
   rather than editing the other branch.
4. Commit small, focused, locally verified changes to the assigned branch. Never
   force-push, rebase a shared branch, merge another workstream, or push any
   branch without explicit user approval.
5. Do not copy `.env` files, credentials, private menu datasets, generated test
   artifacts, or session tokens between worktrees. Use documented examples and
   synthetic fixtures only.
6. Before handoff, record commit SHA, changed files, commands run, results,
   known limitations, and integration notes in `docs/DEVELOPMENT_LOG.md` and
   `docs/PHASE4C_PARALLEL.md`.

The current user checkout at `/Users/surajnayak/palate` may contain uncommitted
work. Treat it as read-only until its owner explicitly chooses how to integrate
it; do not reset, clean, stash, commit, or copy from it automatically.
