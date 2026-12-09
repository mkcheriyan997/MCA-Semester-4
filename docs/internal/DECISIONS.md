# Decisions (F1–F2)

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

## F2 (2026-12-09)

| # | Decision | Reason |
|---|---|---|
| D14 | Two database roles: owner `ethiclens` (migrations/CLI/tests) and runtime `ethiclens_app` (API; NOSUPERUSER NOBYPASSRLS, no DELETE grants) | Least privilege; RLS is only meaningful for a non-owner, non-bypass role |
| D15 | Tenant isolation = RLS with transaction-local GUCs set in an `after_begin` hook + composite `(institution_id, id)` foreign keys | Defence in depth beyond application checks; context cannot leak across pooled connections |
| D16 | EC roles are **derived from appointment records** on every request, never stored as grants | SEC-19 / FR-APP-06-R1: no standing privileges; revocation/expiry effective immediately |
| D17 | Platform admins see governance metadata only (no appointments/studies/assignments/conflicts) | FR-IAM-03: administrators get no confidential, review or voting rights |
| D18 | Minimal `studies`/`review_assignments`/`conflict_declarations` are synthetic-only fixtures (CHECK `is_synthetic`) | Needed to test assignment/recusal; F6 owns the real submission model |
| D19 | Server-side sessions in HttpOnly SameSite=Strict cookies + CSRF token + Origin allow-list; hash routing retained | No credentials in web storage; tokens in URL fragments never reach server logs |
| D20 | HTTP (non-Secure) cookies allowed only in development/test **and** for loopback hosts; production settings refuse it | Local dev runs on plain HTTP; the exception must not carry into production |
| D21 | Audit: separate governance trail (RET-12, hash-chained) and security log (RET-01); statement-level immutability triggers; inserts without RETURNING | DSEC-03; immutability even for empty matches; runtime role can append entries it cannot read |
| D22 | Retention is evaluation-only; automatic disposal disabled by CHECK constraint | DSEC-11 periods await qualified review (OI-SA4-05, OI-SA2b-01) |
| D23 | No default credentials; first platform admin via explicit CLI invitation (passwordless, single-use activation link via Mailpit) | Prompt rule; avoids predictable bootstrap passwords |
| D24 | In-process rate limiter + persistent DB lockout | Zero extra services for F2; shared limiter needed for multi-instance (F9) |
| D25 | Split locks: `requirements.lock` (runtime, Dockerfile) and `requirements-dev.lock` (setup/CI); `email-validator`/`dnspython` dropped for an in-house email check | dnspython CVEs without a Python 3.10 fix; keep runtime lock audit-clean |
| D26 | Dev-only accepted risk: `filelock` 4.1.0 (pulled by pip-audit's cache) has advisories fixed only in 4.3.0 (needs Python ≥3.11) | Dev tooling only, not shipped; revisit with a Python upgrade |
| D27 | Ruff line length 120; E501 ignored in `migrations/versions/*` | Embedded SQL/reference data readability |
| D28 | All SQLAlchemy engines use `hide_parameters=True` | **Incident (2026-12-09, F2A):** a failed `CREATE ROLE` statement echoed bound parameters, printing the generated `ethiclens_app` password in the assistant's tool output (local only, not committed or logged to files). The role had not been created; the password was rotated in `.env` before first use. Parameters are now never included in error messages |
| D29 | Least-privilege people picker (`GET /institutions/{id}/people`, id + name of active members) for duty holders without `institution.user.read` | Member Secretary / HoI must pick people without seeing emails/statuses |
| D30 | Public health endpoints are minimal (status booleans, no versions/models/errors); details at `/admin/diagnostics` (`platform.diagnostics.read`) | Prompt requirement; reduce reconnaissance surface |
