# Handover

_For the next assistant session (Claude Code or Codex). Read AGENTS.md first._

## Resume procedure
```bash
cd ~/EthicLens && git status && git log --oneline -5
scripts/setup.sh             # idempotent; fills missing secrets in .env, never overwrites real ones
scripts/status.sh            # what is running
scripts/start.sh             # idempotent; applies migrations (owner role), starts API as ethiclens_app
scripts/test.sh all          # must pass before new work (integration/e2e need the running stack)
```

## State at handover (2026-12-09)
- F2 complete and committed (IDs in `CHECKPOINTS.md`). Working tree clean at hand-off.
- Dev DB `ethiclens` is at Alembic `0005`. It contains **synthetic** fixtures from e2e runs and one
  `seed-demo` run (all `is_synthetic`, `@example.test`).
- `.env` (gitignored) now also holds `ETHICLENS_DB_APP_PASSWORD`, `ETHICLENS_SECRET_KEY`,
  `ETHICLENS_MFA_ENCRYPTION_KEY`. Losing `SECRET_KEY` invalidates sessions/tokens/recovery codes; losing
  `MFA_ENCRYPTION_KEY` makes enrolled TOTP secrets undecryptable (users must re-enrol). Back them up with
  the DB if the data matters.
- Demo credentials (synthetic, random): `.run/demo-credentials.txt` (mode 600, gitignored); e2e fixtures
  `.run/e2e-fixtures.json` (recreated by every Playwright run).

## How to demo F2
1. `scripts/start.sh`, open http://127.0.0.1:5173/#/login, Mailpit UI http://127.0.0.1:8025.
2. Use an account from `.run/demo-credentials.txt` (regenerate with
   `cd backend && .venv/bin/python -m app.cli seed-demo`). Staff accounts enrol TOTP on first sign-in.
3. Fresh database only: `python -m app.cli bootstrap-admin --email you@example.test --name "…"` then activate
   from the Mailpit message (refused when a platform admin already exists).

## Open items carried forward (not F2 blockers)
1. Upstream deprecation warnings (FastAPI telemetry `opentelemetry._logs`; Starlette TestClient `httpx2`).
2. Container backend has no AI endpoint by design (F9 decision).
3. Embedding model choice / evaluation (F3/F5).
4. Reference gaps (Master Implementation Plan, standalone HEGEA spec, Common Forms originals).
5. No Git remote; CI workflow defined but not executed. Independent code review still outstanding.
6. Lockfiles pin versions but not hashes; `filelock` dev-only advisory accepted (D26).
7. F2 limitations: in-process rate limiter; audit chain not externally anchored; dev owner is superuser;
   API path deviations from D_API_Catalogue (scope register); appointment lifecycle partial; open issues
   OI-B2-06, OI-B4A-02, OI-SA4-05, OI-SA2b-01 answered only by restrictive defaults.
8. Security note D28: one generated DB app password was exposed in assistant tool output during F2A and
   rotated before use.

## Next action
Await user review of the F2 report. Do **not** start F3 without instruction.
