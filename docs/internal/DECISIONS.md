# Decisions (F1)

| # | Decision | Reason |
|---|---|---|
| D1 | Backend runs in a host venv (`backend/.venv`) on 127.0.0.1:8000 during development | Ollama is localhost-only; containers cannot reach it without changing its exposure |
| D2 | Portable container sets `ETHICLENS_RUNTIME=container`; loopback AI URL ⇒ `DisabledProvider(status=misconfigured)` | Prevents silently pointing at the container's own loopback |
| D3 | Readiness: DB failure ⇒ 503 `not_ready`; AI failure ⇒ 200 `degraded` | Degraded AI must not disable manual workflows |
| D4 | pgvector image `pgvector/pgvector:0.8.7-pg17-bookworm` (digest pinned), DB port 55432 | Stable 0.8.x line; 55432 free and distinct from LabOps 5433 |
| D5 | Mailpit `axllent/mailpit:v1.34.1` (digest pinned), 1025/8025 on 127.0.0.1 | Free, local dev mail capture |
| D6 | Compose project/containers/network/volume all prefixed `ethiclens` | Isolation from LabOps (`app_default`, `labops-*`) |
| D7 | Frontend uses Vite dev proxy for `/api`; backend CORS limited to 127.0.0.1/localhost:5173 | No cross-origin exposure |
| D8 | Hash routing, no router dependency, in F1 | Only two views; avoid premature dependency |
| D9 | Qwen3 `think=false` by default in adapter | Thinking mode ~4x slower in F0 tests; configurable per request |
| D10 | Scripts verify pidfile ownership (command + cwd) before signalling; never delete volumes | Never stop non-EthicLens processes or lose data |
| D11 | `OTEL_SDK_DISABLED=true` exported by scripts and container | FastAPI 0.162 bundles OTel hooks; exports only if configured, disabled as defence in depth |
| D12 | Integration tests opt-in via `ETHICLENS_RUN_INTEGRATION=1`; when enabled they fail (never skip) on missing services | A mock pass is not live evidence |
| D13 | Python deps resolved for Python 3.10.12 (system interpreter, project venv only) | Do not alter system Python |
