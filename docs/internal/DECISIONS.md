# Decisions (F1–F3)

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
| D31 | KB originals in a content-addressed, read-only store under gitignored `.data/kb/originals/`; SHA-256 re-verified on every read (409 + security log on mismatch). References (`~/EthicLens-References`) and acquired sources (`~/EthicLens-Sources`) stay outside Git and are never modified | Originals must not enter Git; tampering must be detectable at use time |
| D32 | KB versions are immutable (triggers); a new version **supersedes** and never overwrites; RLS splits global rows from institution rows, and writes need an explicit `ethiclens.kb_write` mode (`global`/`tenant`) set only after authorisation | FR-KB-01 history and citation; tenant isolation of institution SOPs |
| D33 | Embedding model `BAAI/bge-small-en-v1.5` @ `5c38ec7c…` (MIT), local CPU, offline, weights SHA-256-verified; behind `EmbeddingProvider`; config key (repo, revision, weights hash, pooling, max tokens, query instruction) stored with every vector | Zero spend, no runtime downloads, reproducible vectors (FR-AIA-09-R1); the only download authorised for F3 |
| D34 | Extraction in an rlimited child process (2 GB, 300 s CPU, 360 s wall); file signature check; macro, legacy-OLE and encrypted input refused; zip part limit of 2,000 and `[Content_Types].xml` limit of 1 MB. **No OCR** | Untrusted documents; OCR not authorised, so scanned pages are reported as coverage gaps rather than guessed |
| D35 | Hybrid retrieval = BM25 (`kbtok-1`, k1 1.2, b 0.75, statistics computed over the caller's visible passages only) + exact cosine, fused by RRF (k 60, 50 candidates); exact clause/Box/Table/requirement-ID references resolved outside ranking | Measured: hybrid has the best MRR and nDCG@10 (benchmark); exact references must not depend on ranking |
| D36 | Exact vector scan, no ANN index | 1,856 vectors: scan p50 ≈ 9 ms; an ANN index would add recall loss for no benefit. Revisit above about 100k passages |
| D37 | `kb_weak_similarity = 0.60` plus a keyword-overlap rule (≥2 shared tokens in the top 5) | Calibration grid 0.50–0.80 (`benchmark.json`): all 35 answerable questions stay unflagged at every threshold; flagged negatives rise from 0/5 (0.50) to 3/5 at 0.60 and stay at 3/5 up to 0.80, because the overlap rule keeps the other two. 0.60 is the lowest threshold on that plateau, which leaves the widest margin below the answerable top-1 cosines (≥ 0.711) for unseen queries. **Limitation:** 2 of 5 negatives (GDPR Q37, SER timeline Q31) are not flagged, and 5 negatives make this a development calibration, not a validated threshold |
| D38 | Evidence verdict vocabulary is only "Evidence verified" / "Failed (reason)"; interpretation and applicability are always "not verified (F5)"; inaccessible institution citations are answered as nonexistent | FR-AIA-05-R1: passing fidelity alone never verifies a finding; no existence oracle across tenants |
| D39 | Platform-scoped roles (incl. `platform_knowledge_steward`) are refused by the governance API `_grant` (`platform_scoped_role_not_grantable_via_api`); granted only by CLI `grant-platform-role` | No self-service path to global KB write |
| D40 | Accepted residual risk (2026-12-11): pillow 12.3.0 (runtime, via pdfplumber; 42 advisories, fix 13.0.0) and filelock 4.1.0 (embeddings/dev; 44 advisories, fix 4.2.1/4.3.0); torch +cpu cannot be audited from PyPI | No fixed version supports Python 3.10. Our code never decodes images with pillow; extraction runs in the rlimited child; filelock is only used for the offline model load. Revisit with the Python upgrade |
| D41 | Embedding dependencies in a separate `requirements-embeddings.txt` / `.lock` (PyTorch CPU index); `requirements-dev.lock` includes them; runtime `requirements.lock` excludes torch | Keep the API image small; GPU wheels are not needed |
| D42 | `benchmarks/retrieval/` is a **retrieval-development** fixture (40 questions, engineer-written from extracted text), not the FR-AIA-14/FR-ELG-02 benchmark | That benchmark needs independent expert labels, a held-out set and approval; this one must not be presented as such |
