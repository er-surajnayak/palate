# Palate Documentation Index

Central entry point for Palate product requirements, architecture specifications, audits, and phase reports.

## Master Specification & Architecture
- [Product Requirements Document (PRD)](PRD.md) — Complete product, functional, API (84 endpoints), security, deployment, NFR, testing, and roadmap specification
- [System Architecture](architecture/SYSTEM_ARCHITECTURE.md) — Layered frontend/backend/storage/edge/CI/CD architecture and security boundaries
- [Database Architecture](architecture/DATABASE_ARCHITECTURE.md) — 16-table ER diagram, Alembic migrations (`0001`–`0007`), RLS, and immutable snapshot model
- [AI, Embedding & RAG Architecture](architecture/AI_AND_RAG_ARCHITECTURE.md) — Provider matrix, dish-level `gemini-embedding-001` sync, exact 10-stage RAG pipeline, AI Menu Studio, and Groq Whisper STT
- [User Flows](architecture/USER_FLOWS.md) — 16 end-to-end Mermaid flows mapped to routes, APIs, tables, and recovery paths

## Engineering Logs, Audits & Stabilization Reports
- [Development Log](DEVELOPMENT_LOG.md) — Chronological engineering log and test results
- Master Feature Gap Analysis (`docs/master-feature-audit/MASTER_FEATURE_GAP_ANALYSIS.md`, on branch `step2/platform-stabilization`) — Read-only repository-wide audit (155 features)
- Step 2 Stabilization Reports (`docs/step2-stabilization/STEP2_COMPLETION_REPORT.md` & `FINAL_ACCEPTANCE_GATE.md`, on branch `step2/platform-stabilization`) — Security hardening and migration `0007`
- Dashboard Visual Redesign Report (`docs/admin-dashboard-integration/ADMIN_DASHBOARD_INTEGRATION_REPORT.md`, on branch `feature/palate-dashboard-visual-redesign`) — Iteration 1 & Iteration 2 high-contrast charcoal/black redesign

## Historical Phase Specifications
- [Phase 1: Ingestion & Update Engine](phase1-architecture.md)
- [Phase 2A: Database Architecture](phase2a-database-architecture.md)
- [Phase 2B: Backend Architecture](phase2b-backend-architecture.md)
- [Phase 2C: Frontend Architecture](phase2c-frontend-architecture.md)
- [Phase 4A Comparison Report](phase4a-comparison-report.md)
- [Phase 5D Optimization Report](PHASE5D_OPTIMIZATION_REPORT.md)
- [Phase 6.2 Staging Acceptance Report](PHASE6_2_ACCEPTANCE_REPORT.md)
- [Supabase CLI Workflow](supabase-cli-workflow.md)
