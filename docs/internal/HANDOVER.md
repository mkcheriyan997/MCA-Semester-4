# Handover

_For the next assistant session (Claude Code or Codex). Read AGENTS.md first._

## Resume procedure
```bash
cd ~/EthicLens && git status && git log --oneline -5
scripts/status.sh            # what is running
scripts/start.sh             # idempotent
scripts/test.sh all          # must pass before new work
```

## State at handover (2026-12-09)
- F1 complete and committed (commit IDs in `CHECKPOINTS.md`). Working tree clean at hand-off.
- Dev stack may still be running; `scripts/stop.sh` stops only EthicLens.
- `.env` exists locally (random DB password, gitignored). If lost, the DB volume `ethiclens_pgdata`
  keeps the old password: recreate `.env` with the same password, or (only with user consent)
  remove the volume.

## Open items carried forward (not F1 blockers)
1. Upstream deprecation warnings: FastAPI 0.162 telemetry imports deprecated `opentelemetry._logs`;
   Starlette TestClient recommends `httpx2`. Harmless now; revisit on next dependency update.
2. Container backend has no AI endpoint by design (Ollama is localhost-only). Deployment AI access
   needs an explicit, authorised decision (F9).
3. Embedding model choice, 14B comparison, long-context and assessment-quality evaluation pending (F3/F5).
4. Reference gaps: final Master Implementation Plan and standalone HEGEA spec not present;
   Common Forms originals partial (see `knowledge/source_manifest/REFERENCE_INVENTORY.md`).
5. No Git remote; CI workflow is defined but inactive until a remote is authorised.

## Next action
Await user review of the F1 report. Do **not** start F2 without instruction. For F2, read only the
S0/S1 rows of the allocation CSV relevant to identity/roles/access (e.g. module M01) and preserve IDs.
