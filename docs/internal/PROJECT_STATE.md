# Project state

_Last updated: 2026-12-09 (Claude Code, Opus 5.5)_

**Current checkpoint: F1 application foundation — COMPLETE (verified); awaiting review before F2.**
F2 (authentication/database/permissions) has NOT started.

## What exists
- Frontend: landing page + dashboard shell with live component status; planned modules shown disabled ("Planned · F2…F8").
- Backend: FastAPI app factory, env-based settings (`ETHICLENS_*`), JSON logging (metadata only), uniform JSON errors, request IDs, scoped CORS.
- Health: `/api/v1/health/live`, `/api/v1/health/ready` (ready / degraded / not_ready).
- DB: `ethiclens-postgres` (pgvector 0.8.7, PostgreSQL 17.12) on 127.0.0.1:55432; Alembic `0001_enable_pgvector` applied.
- AI: `AIProvider` interface; `OllamaProvider` (health, model check, generate with options/timeouts, typed errors); `DisabledProvider`; container runtime rejects loopback URLs (`misconfigured`).
- Mail: `ethiclens-mailpit` (SMTP 1025, UI 8025) + `app.core.mail.send_mail`.
- Workers: `JobQueue` interface scaffold only (no implementation).
- Portable backend image `ethiclens-backend:dev` (compose profile `container`) built and smoke-run once; not running.
- Scripts: setup/start/stop/status/test/labops_check.

## Not done / deliberately out of scope for F1
Auth, domain models, knowledge import, extraction, retrieval, HEGEA, workflows, persistent queue, cloud.

## Blockers
None for F1. See `HANDOVER.md` for open items carried forward.
