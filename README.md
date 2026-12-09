# EthicLens

A cloud-based intelligent research ethics evaluation and institutional governance platform —
**development build (checkpoints F1–F2: foundation, database, authentication, authorization)**. Not production-ready; makes no claim of regulatory
compliance or institutional approval. Synthetic data only.

## Stack
React 19 + TypeScript + Vite + Tailwind CSS · FastAPI + Pydantic + SQLAlchemy + Alembic ·
PostgreSQL 17 + pgvector · Ollama (local Qwen3 8B) behind a provider-independent AI interface ·
Mailpit · Pytest, Vitest, Playwright · Docker Compose.

## Quick start (Ubuntu, no sudo)
```bash
scripts/setup.sh     # .env with random DB/app passwords and keys, backend venv, npm ci, Playwright chromium
scripts/start.sh     # DB + Mailpit (Docker), migrations, backend :8000, frontend :5173
scripts/test.sh all  # backend unit + live integration, frontend unit/build, browser smoke
scripts/stop.sh      # stop EthicLens only (data volume kept)
```
Open http://127.0.0.1:5173 (status: `#/dashboard`, sign in: `#/login`), API docs
http://127.0.0.1:8000/docs, Mailpit http://127.0.0.1:8025.

Accounts (no default credentials exist):
```bash
cd backend
.venv/bin/python -m app.cli bootstrap-admin --email you@example.test --name "Your Name"  # fresh DB only; activate via Mailpit
.venv/bin/python -m app.cli seed-demo   # synthetic demo users -> .run/demo-credentials.txt (dev only)
```

Prerequisites: Python 3.10, Node ≥ 22.12, Docker + Compose v2, Ollama on 127.0.0.1:11434 with
`qwen3:8b` (optional — without it the app runs in `degraded` mode).

## Layout
```
frontend/                 React app (landing, status, sign-in/MFA, role-aware governance workspace)
backend/app/core/         config, logging, errors, db engines, mail, security primitives, clock, rate limit
backend/app/api/          HTTP routes (health, diagnostics) and request dependencies (session, CSRF, authz)
backend/app/modules/      identity (auth), governance (institutions, committees, appointments), audit
backend/app/engines/authz ENG-08 permission & recusal policy engine (pure)
backend/app/db/           declarative base, tenant-context sessions (RLS)
backend/app/ai/           AIProvider interface, Ollama adapter, factory
backend/app/workers/      queue interface scaffold (later checkpoints)
backend/migrations/       Alembic 0001 pgvector · 0002 schema · 0003 roles/permissions · 0004 runtime role/RLS/audit · 0005 role separation
backend/tests/            unit + integration (ETHICLENS_RUN_INTEGRATION=1)
knowledge/                source manifest, requirements, rule packs, AI profiles (no content imported)
benchmarks/ infrastructure/ scripts/ docs/ .github/workflows/
```

## Health model
- `GET /api/v1/health/live` — process liveness only.
- `GET /api/v1/health/ready` — real DB query + pgvector check + AI availability:
  `ready` (200), `degraded` (200, AI unavailable; manual workflow still available),
  `not_ready` (503, database unavailable). Public output is minimal (statuses/booleans only);
  versions and error detail are at `GET /api/v1/admin/diagnostics` (platform administrators).

## Isolation
All EthicLens resources are named `ethiclens*` (compose project, containers, network, volume) and
bind to 127.0.0.1. Existing LabOps services on this machine are not touched. Contributor and agent
rules: see `AGENTS.md`.
