# Test status

_Last run: 2026-12-09 12:31 IST, `scripts/test.sh all` with the live stack running. Full output:
`evidence/F1/test_all.txt`. Exit code 0._

| Suite | Command | Result |
|---|---|---|
| Backend lint | `ruff check app tests migrations` | All checks passed |
| Backend unit (mocked + unused-port adapter) | `pytest tests/unit` | **27 passed**, 0 failed, 0 skipped |
| Backend integration (LIVE: PostgreSQL/pgvector, Alembic head, Ollama qwen3:8b generation, /ready, Mailpit) | `ETHICLENS_RUN_INTEGRATION=1 pytest tests/integration` | **5 passed** |
| Frontend lint + typecheck | `npm run lint && npm run typecheck` | passed |
| Frontend unit (Vitest, mocked fetch: ready/degraded/not_ready/unreachable) | `npm test` | **5 passed** |
| Frontend production build | `npm run build` | passed |
| Browser smoke (Playwright Chromium, live stack + routed failure simulations) | `npx playwright test` | **6 passed** |

Covered paths: liveness; readiness ready / degraded (AI unavailable, degraded, disabled, misconfigured) /
not_ready (DB down, 503); Ollama adapter success, model missing, connection refused, timeout, HTTP
404/500/503, invalid JSON, real unused localhost port; container loopback rejection; DB unreachable
probe does not raise; JSON error shapes without leaking internals; secret not in settings repr.

Additional manual verifications (evidence in `evidence/F1/`):
- `lifecycle.txt`: stop → ports released, volume kept; forged pidfile → foreign process NOT killed; start → ready; repeat start idempotent.
- Portable backend container: built and run once on 127.0.0.1:8001 → DB ok over `ethiclens_net`, AI `misconfigured`, overall `degraded`, non-root user; container removed afterwards.
- `labops_before.txt` / `labops_after.txt`: LabOps identical (only additions: `ethiclens_net`, `ethiclens_pgdata`).

Known warnings (upstream, non-blocking): FastAPI 0.162 telemetry imports deprecated `opentelemetry._logs`;
Starlette TestClient suggests `httpx2`.

Not executed in F1: CI workflow (no remote); accuracy/quality evaluation of AI output (out of scope).
