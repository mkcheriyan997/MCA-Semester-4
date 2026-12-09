# Test status

_Last run: 2026-12-09 ~13:46 IST, `scripts/test.sh all` with the live stack running (F2 code). Exit 0.
Output: `evidence/F2/full_suite_f2d.txt`; per-test integration list: `evidence/F2/backend_integration_tests.txt`._

| Suite | Command | Result |
|---|---|---|
| Backend lint | `ruff check app tests migrations` | All checks passed |
| Backend unit | `pytest tests/unit` | **73 passed** (F1 27 incl. 2 adapted + 46 new: policy engine incl. 23:59 boundaries, credential primitives, config guards, health minimisation, security headers) |
| Backend integration (live PostgreSQL/Mailpit/Ollama; F2 tests on disposable `ethiclens_t_*` DBs via runtime role) | `ETHICLENS_RUN_INTEGRATION=1 pytest tests/integration` | **85 passed** (F1 5 + auth 23 + authz 34 + database 23) |
| Frontend lint + typecheck | `npm run lint && npm run typecheck` | passed (ESLint bans raw-HTML sinks and web storage) |
| Frontend unit (Vitest) | `npm test` | **17 passed** (F1 5 adapted + 12 auth/shell/XSS/CSRF/error states) |
| Frontend production build | `npm run build` | passed; CSP meta injected |
| Browser e2e (Playwright Chromium, live stack) | `npx playwright test` | **12 passed** (F1 smoke 6, adapted to minimal public status; F2 6) |

## F2 coverage (negative tests included)
- Authentication: generic errors (wrong password = unknown user), per-account limit → 429, persistent
  lockout (correct password still refused), per-IP limit, status-specific errors only after a correct
  password, logout revokes server session, idle and absolute expiry, CSRF token and Origin required (also
  for anonymous login), insecure cookie refused for non-loopback host, MFA required before staff access,
  TOTP replay refused, MFA attempt limit revokes session, enrolment + single-use recovery codes, session
  token rotation after MFA, password change revokes other sessions, forgot-password generic and reset
  single-use + expiry, registration requires verification (no enumeration), invitation activation single-use
  + expiry, suspension effective next request + reactivation, no plaintext secrets in DB/logs.
- Authorization: 12-role study access matrix, foreign vs missing study indistinguishable (404), recusal
  overrides chair, admin no review/vote, denials audited, 23:59 institution-time expiry, renewal continuity,
  revocation next request + history kept + no reinstatement, suspension/reinstatement, agreement required,
  future appointment not valid, no self-grant/escalation (incl. direct SQL), HoI ⟂ EC (API + DB trigger),
  single-holder overlap, cross-institution administration denied, platform admin metadata-only, membership
  suspension removes tenant access, auditor scope, Member Secretary assignment rules, expert time-box,
  people picker least privilege.
- Database/audit: runtime role attributes, no-context = no rows, tenant isolation + WITH CHECK, RLS cannot be
  disabled, no policy/reference-data tampering, no pooled-connection leakage, composite FK, synthetic-only
  fixtures, append-only stores (UPDATE/DELETE/TRUNCATE, owner and runtime), separate stores, hash-chain
  tamper detection, sanitiser, retention never deletes, migrations fresh / round-trip / from F1 / model parity,
  bootstrap CLI explicit + single + passwordless, real delivery to Mailpit only, logs free of credentials.
- UI/e2e: researcher flow + unauthorized state, reviewer vs recused member, admin invitation → Mailpit
  activation → MFA enrolment → recovery codes → audit view, hostile name rendered literally, password
  recovery via Mailpit, session removal → explained sign-in, platform admin tools vs committee records.

Other evidence (`evidence/F2/`): `lifecycle.txt` (stop/start/idempotent start, ports released, volume kept,
headers), `dev_db_*` (upgrade 0001→0005, final state), `fresh_clone_backend.txt`, `pip_audit_runtime.txt`
(no known vulnerabilities), `detect_secrets.txt` (false positives reviewed), `labops_before/after.txt` (identical).

Not executed: CI workflow (no remote); penetration test; load/performance tests; accessibility audit;
production (HTTPS) cookie path end-to-end (covered by settings/unit tests only).
Known warnings (upstream): FastAPI telemetry `opentelemetry._logs` deprecation; Starlette `httpx2` suggestion.
