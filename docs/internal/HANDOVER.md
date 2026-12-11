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

## State at handover (2026-12-11)
- **F3:** technically complete and committed (IDs in `CHECKPOINTS.md`). Working tree clean at hand-off. Remote: see
  "Git remote" below.
- **Dev DB `ethiclens`:** at Alembic `0006`, with the dev KB built by
  `kb-bootstrap` → `kb-worker` → `kb-link` (36 versions, 1,868 passages, 1,856 embeddings).
  To rebuild from scratch (synthetic and public data only):
  `cd backend && .venv/bin/alembic downgrade 0005 && .venv/bin/alembic upgrade head && .venv/bin/python -m app.cli kb-bootstrap && .venv/bin/python -m app.cli kb-worker && .venv/bin/python -m app.cli kb-link`.
  This takes about 100 s and peaks at about 2 GB RSS.
- **Data outside Git:**
  - `.data/models/BAAI__bge-small-en-v1.5/<rev>/`: model weights plus `MANIFEST.json`. Required for semantic search. `scripts/setup.sh` reports whether it is present but never downloads it.
  - `.data/kb/`: preserved originals. Rebuilt from the sources below.
  - `~/EthicLens-References`: read-only.
  - `~/EthicLens-Sources/common_forms/2026-12-09/`: acquired forms, with `ACQUISITION_NOTES.md` and manifests.
- **Secrets and credentials:** `.env` as in F2. Demo credentials in `.run/demo-credentials.txt`.
- **F2 history:** retained in git (`git show 2e093d8:docs/internal/HANDOVER.md`).

## How to demo F3
1. `scripts/start.sh`, then sign in as a staff user from `.run/demo-credentials.txt` (or an e2e fixture user).
2. Open "Knowledge base" → Search, and try:
   - "What is the quorum for an ethics committee meeting?" in Hybrid mode: Box 4.2, PDF p. 45 (printed 30);
   - "4.6.3", an exact clause match;
   - a requirement ID such as one from the Requirement baseline list.
   Then use "Check a quotation…".
3. Sources → SRC-031 shows the scanned-page coverage warning and the verified original download.
4. A `knowledge_steward` (granted by the institution admin under Roles) can register an institution SOP under
   Ingestion. Platform KB management needs `python -m app.cli grant-platform-role`.

## Open items carried forward (not F2 blockers)
1. Upstream deprecation warnings (FastAPI telemetry `opentelemetry._logs`; Starlette TestClient `httpx2`).
2. Container backend has no AI endpoint by design (F9 decision).
3. Embedding model chosen and measured for F3 (D33). Expert-labelled evaluation (FR-AIA-14) still outstanding.
4. Reference gaps (Master Implementation Plan, standalone HEGEA spec, Common Forms originals).
5. CI workflow defined but not executed. Independent code review still outstanding.
6. Lockfiles pin versions but not hashes; `filelock` dev-only advisory accepted (D26).
7. F2 limitations: in-process rate limiter; audit chain not externally anchored; dev owner is superuser;
   API path deviations from D_API_Catalogue (scope register); appointment lifecycle partial; open issues
   OI-B2-06, OI-B4A-02, OI-SA4-05, OI-SA2b-01 answered only by restrictive defaults.
8. Security note D28: one generated DB app password was exposed in assistant tool output during F2A and
   rotated before use.

9. **F3 dependencies:**
   - OCR authorisation, or a text-layer edition, for SER 2026 pages 14–54.
   - ICMR-hosted Common_Forms.pdf (DNS failure; retry).
   - 120 registry sources not ingested.
   - Qualified review of the requirement-passage links and the manual-verification flags.
   - Expert-labelled benchmark.
   - Two negative benchmark questions not flagged by the weak-evidence rule (D37).
   - pillow and filelock residual risk (D40).

## Git remote
On user instruction (2026-12-11) the repository is pushed to `https://github.com/mkcheriyan997/MCA-Semester-4`
(`origin`, branch `main`). Push only on explicit user instruction. Never push `.env`, `.run/`, `.data/`, logs,
references or model weights (all gitignored).

## Next action
Await user review of the F3 report. Do **not** start F4 without instruction.
