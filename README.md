# EthicLens

A cloud-based intelligent research ethics evaluation and institutional governance platform —
**development foundation (checkpoint F1)**. Not production-ready; makes no claim of regulatory
compliance or institutional approval. Synthetic data only.

## Stack
React 19 + TypeScript + Vite + Tailwind CSS · FastAPI + Pydantic + SQLAlchemy + Alembic ·
PostgreSQL 17 + pgvector · Ollama (local Qwen3 8B) behind a provider-independent AI interface ·
Mailpit · Pytest, Vitest, Playwright · Docker Compose.

## Quick start (Ubuntu, no sudo)
```bash
scripts/setup.sh     # .env with random DB password, backend venv, npm ci, Playwright chromium
scripts/start.sh     # DB + Mailpit (Docker), migrations, backend :8000, frontend :5173
scripts/test.sh all  # backend unit + live integration, frontend unit/build, browser smoke
scripts/stop.sh      # stop EthicLens only (data volume kept)
```
Open http://127.0.0.1:5173 (dashboard: `#/dashboard`), API docs http://127.0.0.1:8000/docs,
Mailpit http://127.0.0.1:8025.

Prerequisites: Python 3.10, Node ≥ 22.12, Docker + Compose v2, Ollama on 127.0.0.1:11434 with
`qwen3:8b` (optional — without it the app runs in `degraded` mode).

## Layout
```
frontend/                 React app (landing page + dashboard shell, live status)
backend/app/core/         config, logging, errors, db, mail
backend/app/api/          HTTP routes (/api/v1/health/live, /api/v1/health/ready)
backend/app/ai/           AIProvider interface, Ollama adapter, factory
backend/app/{modules,engines,workers}/   later checkpoints (workers: queue interface scaffold)
backend/migrations/       Alembic (0001 enables pgvector)
backend/tests/            unit + integration (ETHICLENS_RUN_INTEGRATION=1)
knowledge/                source manifest, requirements, rule packs, AI profiles (no content imported)
benchmarks/ infrastructure/ scripts/ docs/ .github/workflows/
```

## Health model
- `GET /api/v1/health/live` — process liveness only.
- `GET /api/v1/health/ready` — real DB query + pgvector check + AI availability:
  `ready` (200), `degraded` (200, AI unavailable; manual workflow still available),
  `not_ready` (503, database unavailable).

## Isolation
All EthicLens resources are named `ethiclens*` (compose project, containers, network, volume) and
bind to 127.0.0.1. Existing LabOps services on this machine are not touched. Contributor and agent
rules: see `AGENTS.md`.
