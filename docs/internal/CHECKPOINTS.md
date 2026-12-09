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
