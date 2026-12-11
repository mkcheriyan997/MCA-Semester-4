# Test status

_Last run: 2026-12-11 13:33 IST (08:03 UTC), `scripts/test.sh all` with the live stack running (F3 code, committed unchanged as
`e7c32d1`). Exit 0, wall time 114 s. Output: `evidence/F3/full_suite_f3.txt`._

| Suite | Command | Result |
|---|---|---|
| Backend lint | `ruff check app tests migrations` (+ `ruff --config backend/pyproject.toml check benchmarks`) | All checks passed |
| Backend unit | `pytest tests/unit` | **110 passed** (F1/F2 73 + F3 37: textnorm, BM25, RRF, chunking, file-type guards, xlsx, link parsing, evidence vocabulary, global-scope policy, embedding config key, benchmark fixture) |
| Backend integration (live PostgreSQL/Mailpit/Ollama, real documents, real embedding model; disposable `ethiclens_t_*` DBs) | `ETHICLENS_RUN_INTEGRATION=1 pytest tests/integration` | **119 passed**, 96 s, peak RSS about 2.0 GB (F1 5, F2 auth 23, authz 34, database 23 (updated for 0006 / 17 roles), F3 34) |
| Frontend lint + typecheck | `npm run lint && npm run typecheck` | passed |
| Frontend unit (Vitest) | `npm test` | **25 passed** (F2 17 + F3 8) |
| Frontend production build | `npm run build` | passed |
| Browser e2e (Playwright Chromium, live stack and dev KB) | `npx playwright test` | **15 passed** (F1 smoke 6, the planned-module test updated now that the KB is implemented; F2 6; F3 3) |
| Retrieval benchmark (development fixture, 40 questions) | `cd backend && .venv/bin/python ../benchmarks/retrieval/evaluate.py --out ../docs/internal/evidence/F3/benchmark.json` | hybrid hit@5 0.829, MRR 0.702, nDCG@10 0.724; evidence 46/46, negative controls 135/135, citations 105/105 |
| Dependency audit | `pip-audit -r requirements-dev.lock` | 86 advisories in pillow and filelock, no fix available on Python 3.10: accepted residual risk D40 (`evidence/F3/pip_audit.txt`) |

## F3 coverage (negative tests included)
- **Ingestion:**
  - Outcomes for all 36 versions.
  - Verbatim registry; nothing activated.
  - RTM import counts and reconciliation.
  - SER scanned pages reported as not covered.
  - Versions and content immutable, also for the runtime role.
  - No writes without `kb_write`.
  - Duplicate registration and re-ingest idempotent.
  - Checksum mismatch refused.
  - An interrupted stage rolls back and the retry completes.
  - Locations and printed-page labels checked against the original.
  - Token limit respected, nothing truncated.
  - Footnote markers kept out of verified text.
  - Every passage re-derives from its raw units.
- **Retrieval:**
  - Embedding config and dimensions.
  - Known-vector ordering.
  - Search modes return provenance.
  - Exact references resolved independently of ranking.
  - No-evidence query flagged.
  - Semantic unavailable: 503, while keyword search keeps working.
  - HEGEA linked-evidence interface.
- **Evidence:** exact and normalised fidelity, location mismatch, superseded citation, checksum tamper, nonexistent or foreign citation.
- **Security:**
  - Unauthenticated and role-less access denied.
  - Requirements browser permissioned and labelled.
  - Management permissioned (404 plus audit).
  - Platform-scoped roles not grantable through the API.
  - Institution documents isolated across tenants, superseded by new versions, and injection text kept as data.
  - Unsafe uploads (macro, legacy, wrong signature) refused and audited.
  - Oversize uploads and zip bombs refused.
  - Original download headers checked, and the original withheld on checksum mismatch.
  - Migration 0006 round-trip.
- **UI and e2e:**
  - Navigation follows permissions.
  - Verbatim source text vs baseline paraphrase, never percentages.
  - Hostile markup rendered literally.
  - Insufficient-evidence and semantic-unavailable states.
  - Quotation check never says the finding is verified.
  - Missing-document and OCR warnings.
  - Live search → Box 4.2 at PDF p. 45 (printed 30) → quotation verified, then a wrong quote fails.
  - Original download is an attachment with nosniff and `%PDF-`.
  - Requirement baseline available to the Member Secretary and forbidden to the researcher.

Note: the e2e specs use distinct seeded users per test, because TOTP replay protection refuses a second sign-in by the
same user within one 30-second step.

## F2 coverage (still passing; see F2 run record in `evidence/F2/`) (negative tests included)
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
