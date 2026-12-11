# Checkpoints

Execution checkpoints (not sprint allocations; S0–S3 in the allocation CSV remain scope authority):
F0 readiness · F1 application foundation · F2 authentication/database/permissions · F3 knowledge base
and retrieval · F4 document extraction and classification · F5 HEGEA · F6 submission/reviewer interface ·
F7 end-to-end demonstration · F8 institutional workflows · F9 integration, validation and deployment.

| Checkpoint | Status | Date | Commit(s) | Evidence |
|---|---|---|---|---|
| F0 | Complete (user-reported setup report) | 2026-12-08 | — (pre-repo) | `~/ethiclens-setup/` (outside Git) |
| F1 | Complete — verified, pending user review | 2026-12-09 | `1f743a6b6a1c819a9a58d2263612982f518c1735` (implementation) + following records commit (`git log`) | `docs/internal/evidence/F1/`, `TEST_STATUS.md` |
| F2 | Complete — verified, pending user review | 2026-12-09 | `cdda994` (F2A–F2C backend), `7dd21a1` (F2D UI/e2e), F2E records commit (`git log`) | `docs/internal/evidence/F2/`, `F2_SCOPE_REGISTER.md`, `TEST_STATUS.md` |
| F3 | Technically complete — verified, pending user review; source coverage incomplete (SER 2026 scanned, OCR not authorised); no expert validation | 2026-12-11 | `6a4ee3a` (F3A–F3C backend), `d82a309` (F3D benchmark), `e7c32d1` (F3E frontend), F3 records commit (`git log`) | `docs/internal/evidence/F3/`, `F3_SCOPE_REGISTER.md`, `F3_DESIGN.md`, `TEST_STATUS.md` |

## F1 verification summary (2026-12-09)
- Implementation commit: `1f743a6b6a1c819a9a58d2263612982f518c1735`.
- Fresh-clone check: `scripts/setup.sh` from lockfiles (`pip check` clean, `npm ci` 239 packages) then `scripts/test.sh unit` (27 passed) and `scripts/test.sh frontend` (5 passed, build ok).
- Post-commit LabOps check identical to `evidence/F1/labops_after.txt`.

## F2 verification summary (2026-12-09)
- Work packages: F2A schema/migrations, F2B authentication, F2C authorization/audit (commit `cdda994`),
  F2D frontend + e2e (commit `7dd21a1`), F2E records (this commit).
- Full suite `scripts/test.sh all` exit 0: backend unit 73, integration 85 (disposable DBs), Vitest 17,
  Playwright 12 (`evidence/F2/full_suite_f2d.txt`).
- Fresh clone: backend installs from `requirements-dev.lock`, `pip check` clean, 73 unit tests pass.
- LabOps before/after identical (`evidence/F2/labops_before.txt`, `labops_after.txt`).
- Not F2: knowledge ingestion, embeddings, RAG (F3), submissions/HEGEA/workflows (F5–F8).

## F3 verification summary (2026-12-11)
- **Work packages:**
  - F3A: baseline, registry and reconciliation.
  - F3B: ingestion, provenance and requirement import.
  - F3C: embeddings, vector search and BM25.
  - Commit `6a4ee3a` covers F3A–F3C, together with the hybrid retrieval, evidence verification and API.
  - F3D: benchmark (`d82a309`).
  - F3E: frontend, regression and security verification (`e7c32d1`), plus the records commit.
- **Migration** `0006` (from `0005`), with a round-trip test.
- **Full suite** `scripts/test.sh all`, exit 0: unit 110, integration 119, Vitest 25, Playwright 15 (`evidence/F3/full_suite_f3.txt`).
- **Dev KB:** 36 versions, 35 extracted and embedded, FullWORD refused; 1,868 passages; 1,856 embeddings (`evidence/F3/kb_report.json`, `ingestion_run.txt`).
- **LabOps:** identical to the before-state apart from start times and the Docker default bridge ID after a host reboot (2026-12-11 12:55 IST) (`evidence/F3/labops_before.txt`, `labops_after.txt`).
- **Not F3:** proposal extraction (F4), HEGEA rules and applicability (F5), OCR, expert-labelled benchmark.
