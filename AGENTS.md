# EthicLens — shared agent instructions (Claude Code + Codex)

EthicLens: research ethics evaluation and institutional governance platform. Modular monolith:
React/TS/Vite/Tailwind frontend, FastAPI/Pydantic/SQLAlchemy/Alembic backend, PostgreSQL+pgvector,
Ollama via a provider-independent AI interface, Mailpit for dev mail.

## Before you start (every session, either tool)
1. `git status` and `git log --oneline -5`. Never reset, discard or overwrite work because another tool did it.
2. Read `docs/internal/PROJECT_STATE.md` and `docs/internal/HANDOVER.md`; test evidence in `docs/internal/TEST_STATUS.md`.
3. Only one assistant works in this repo at a time.

## Commands
- Setup (project-local, no sudo): `scripts/setup.sh`
- Start / status / stop: `scripts/start.sh` · `scripts/status.sh` · `scripts/stop.sh` (`--down` removes containers; volume always kept)
- Tests: `scripts/test.sh unit|integration|frontend|e2e|all` (integration/e2e need the running stack)
- LabOps read-only check: `scripts/labops_check.sh > <file outside repo>`
- New migration: `cd backend && .venv/bin/alembic revision -m "..."` (runs as the owner role)
- First platform admin (explicit, passwordless invite via Mailpit): `cd backend && .venv/bin/python -m app.cli bootstrap-admin --email ... --name ...`
- Synthetic demo data (dev only): `cd backend && .venv/bin/python -m app.cli seed-demo` → `.run/demo-credentials.txt`
- Knowledge base (F3, owner role, run from `backend/`):
  - `.venv/bin/python -m app.cli kb-bootstrap`: import the SA-4b registry and RTM, and register the core documents.
  - `kb-worker [--once]`: run the extract and embed jobs.
  - `kb-link`: link requirements to passages.
  - `kb-report --out <file>`: write the coverage report.
  - `grant-platform-role --email ... --role platform_knowledge_steward`: CLI only; the API refuses platform roles.
- Retrieval benchmark (development fixture): `cd backend && .venv/bin/python ../benchmarks/retrieval/evaluate.py --out <file>`

## Ports (all 127.0.0.1)
frontend 5173 · backend 8000 · postgres 55432 · mailpit SMTP 1025 / UI 8025 · backend container (optional) 8001 · Ollama 11434 (host service, not ours)

## Hard rules
- **LabOps is off-limits**: never modify/restart/remove its services, containers (labops-*), networks (app_default), volumes, DB, nginx, or ports 80/443/5000/6080/5433/6380. No global Docker cleanup (`prune`, `down -v` on other projects).
- Ollama stays on 127.0.0.1; do not change its config, stop it to test failures, or download models. Simulate AI failure with mocks / an adapter on an unused port.
- Synthetic data only. No real patient records or confidential proposals. Never log prompts, secrets or document content.
- Data outside Git:
  - `.data/` (gitignored) holds the KB originals store (`.data/kb/`) and the verified embedding model (`.data/models/`). Never commit or download into it without authorisation; the only authorised model is BAAI/bge-small-en-v1.5 @ 5c38ec7c.
  - Acquired official sources live read-only in `~/EthicLens-Sources` (outside Git).
  - No OCR without authorisation.
- Zero spend: no paid APIs, no AWS resources, no remote push without explicit user authorisation (remote `origin` = github.com/mkcheriyan997/MCA-Semester-4, added 2026-12-11 on user instruction).
- References live in `~/EthicLens-References` (read-only, outside Git). Read only what a task needs. Do not invent requirement IDs, remap S0–S3 allocations, or activate rules without qualified review.
- AI is advisory; no autonomous approval; no claims of regulatory compliance or production readiness.
- Scope: work only on the current checkpoint (F0–F9 sequence in `docs/internal/CHECKPOINTS.md`). Do not start the next checkpoint without user instruction.

## Conventions
- Database roles: owner `ethiclens` for migrations/CLI/tests; the API connects as `ethiclens_app` (no superuser,
  no BYPASSRLS, no DELETE). Never point the API at the owner role or weaken RLS/grants to make a feature work.
- Authorization goes through `app.engines.authz` (`check`/`authorize` in `app/api/deps.py`); deny by default,
  audit denials. EC roles derive from appointment records only. Admins get no confidential/review/vote rights.
- Audit: governance trail and security log are separate and append-only; never log or store passwords,
  tokens, recovery codes, TOTP secrets or document content (`audit.sanitize`).
- Integration tests that change data use disposable `ethiclens_t_*` databases (`tests/support/dbtools.py`).
- Backend: `backend/app/{core,api,ai,modules,engines,workers}`; app code depends on `app.ai.AIProvider`, never on a provider directly. Readiness: DB down ⇒ 503 not_ready; AI down ⇒ 200 degraded (manual workflow stays available).
- Pin dependencies (backend `requirements*.txt` + `requirements.lock`; frontend exact versions + `package-lock.json`; images by tag+digest).
- Ruff for Python, ESLint + `tsc` for TS. Tests must pass before commit; record results in `docs/internal/TEST_STATUS.md`.
- At meaningful boundaries update `docs/internal/` records (state, handover, checkpoints, decisions, tests). Review `git status` and the staged diff before committing; keep .env, logs, data, models and references out of Git.
