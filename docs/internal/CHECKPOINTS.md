# Checkpoints

Execution checkpoints (not sprint allocations; S0–S3 in the allocation CSV remain scope authority):
F0 readiness · F1 application foundation · F2 authentication/database/permissions · F3 knowledge base
and retrieval · F4 document extraction and classification · F5 HEGEA · F6 submission/reviewer interface ·
F7 end-to-end demonstration · F8 institutional workflows · F9 integration, validation and deployment.

| Checkpoint | Status | Date | Commit(s) | Evidence |
|---|---|---|---|---|
| F0 | Complete (user-reported setup report) | 2026-12-08 | — (pre-repo) | `~/ethiclens-setup/` (outside Git) |
| F1 | Complete — verified, pending user review | 2026-12-09 | `1f743a6b6a1c819a9a58d2263612982f518c1735` (implementation) + following records commit (`git log`) | `docs/internal/evidence/F1/`, `TEST_STATUS.md` |
| F2 | Not started | — | — | — |

## F1 verification summary (2026-12-09)
- Implementation commit: `1f743a6b6a1c819a9a58d2263612982f518c1735`.
- Fresh-clone check: `scripts/setup.sh` from lockfiles (`pip check` clean, `npm ci` 239 packages) then `scripts/test.sh unit` (27 passed) and `scripts/test.sh frontend` (5 passed, build ok).
- Post-commit LabOps check identical to `evidence/F1/labops_after.txt`.
