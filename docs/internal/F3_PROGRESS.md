# F3 progress record (INTERRUPTED: usage limit, 2026-12-09). Nothing in F3 is committed yet.

HEAD = 2e093d8 (F2E). All F3 work below is UNCOMMITTED in the working tree. The test suite has
NOT been run against F3 changes. Do not commit until the tests pass (AGENTS.md).

## Done (F3A, with parts of F3B/C/D)
- Baseline: LabOps identical to the F2 after-state, recorded in `evidence/F3/labops_before.txt`.
  D28 credential check: `evidence/F3/credential_exposure_check.txt`. The value is found nowhere
  except the assistant transcript.
- Common Forms acquired from the official portal into `~/EthicLens-Sources/common_forms/2026-12-09/`
  (outside Git, read-only).
  - All 32 per-form files are byte-identical to FSF-01..32.
  - The FullPDF/FullWORD bundles were also acquired.
  - main.icmr.nic.in Common_Forms.pdf: DNS failure. See ACQUISITION_NOTES.md and ACQUISITION_MANIFEST*.json.
- Embedding model BAAI/bge-small-en-v1.5:
  - Revision 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a, MIT licence.
  - Stored in `.data/models/BAAI__bge-small-en-v1.5/<rev>/` (gitignored) with MANIFEST.json (SHA-256 verified).
  - Excluded files: pytorch_model.bin and the ONNX export.
- Venv packages installed but NOT yet pinned in requirements files or the lock:
  - torch 2.14.1+cpu (index https://download.pytorch.org/whl/cpu)
  - sentence-transformers 6.3.0
  - pdfplumber 0.11.10 (pdfminer.six 20260107, pypdfium2 5.15.2)
  - defusedxml 0.7.1
  - pgvector 0.4.2
  - plus transitive dependencies. Pre-F3 freeze: scratchpad freeze_before_f3.txt (may be lost).
- Code written (backend):
  - `app/core/config.py`: kb_* and embedding_* settings.
  - `app/db/session.py`: TenantContext.kb_write and the GUC ethiclens.kb_write.
  - `app/engines/authz/policy.py`: scope "global" and `institutions_permitting()`.
  - `app/ai/embeddings.py`: EmbeddingProvider, LocalSentenceTransformer (offline, verified), HashingEmbedder for tests.
  - `app/modules/knowledge/`:
    - `models.py`: 15 tables.
    - `textnorm.py`, `bm25.py` (BM25 + RRF), `chunking.py`.
    - `extract/`: filetypes, pdf, docx, child, runner (rlimited subprocess).
    - `xlsx.py`, `store.py`, `baseline.py`, `ingest.py` (jobs, lease, worker), `links.py`, `report.py`.
    - `search.py`: keyword/semantic/hybrid, exact refs, HEGEA linked-evidence interface.
  - `app/db/registry.py`: knowledge models added.
  - `app/cli.py`: kb-bootstrap, kb-worker, kb-link, kb-report, grant-platform-role.
  - `migrations/versions/0006_knowledge_base.py` (frozen DDL, RLS, immutability, kb_claim_job, roles and permissions).
- Dev DB at 0006, populated by kb-bootstrap + kb-worker + kb-link.
  - That data was extracted with pdf-extract-1 and the old passage-uid salt; the code is now pdf-extract-2 with a pipeline-salted uid.
  - It MUST be reset (synthetic/public data only):
    1. `alembic downgrade 0005 && alembic upgrade head`
    2. `python -m app.cli kb-bootstrap && python -m app.cli kb-worker && python -m app.cli kb-link`
- Measured on the first run (pdf-extract-1, all 36 versions plus embeddings): 97 s wall time, max RSS 2.0 GB (process plus child).

## Findings to carry into the scope register and report
- SER 2026 PDF: machine-readable text on only 2/56 pages (5, 13).
  - Pages 14–54 are 300-dpi JPEG scans.
  - Some pages are vector-outlined glyphs with no text layer.
  - SER is effectively NOT covered.
  - OCR needs authorisation (a system package or OCR model weights).
- NEG 2017:
  - 185/187 pages have text, all covered.
  - 924 passages: 727 provision, 56 box, 19 table, 38 reference.
  - 12 long provisions split into parents plus parts.
  - 176 printed labels validated (PDF 40 = printed 25).
  - 92 passages flagged for manual verification.
- FullWORD.docx bundle refused: 2,471 zip parts including 1,824 ActiveX parts, over the 2,000-part guard. Correct refusal; the per-form DOCX files cover the content.
- RTM import: 4,051 rows.
  - By record kind: 2,386 atomic children, 612 parents, 1,045 requirements, 8 superseded.
  - Source resolution: 3,579 by title rule, 425 explicit SRC, 47 ambiguous (NDCT amendment notifications; CDSCO division notices).
  - Links:
    - 1,294 clause_located
    - 154 page_only
    - 280 not_located (mostly SER scanned pages)
    - 2,323 source_not_ingested
- Three Source_Status_Current values are outside the taxonomy ("Accessed — not extracted": SRC-112/117/126). Kept verbatim; baseline_status NULL.
- Delta: 22 ADD records are new provisional (all 22 match the allocation CSV); 5 UPDATE records are proposed source updates (recorded, NOT applied); 24 blockers are open.

## Remaining work
1. `app/modules/knowledge/evidence.py`:
   - Report fidelity (exact / normalised) separately from citation validity (current / superseded / draft / unverified / missing).
   - Check the passage checksum by re-deriving the text from units and segments.
   - Validate the location.
   - FR-AIA-05-R1 vocabulary: only "Evidence verified" or "Failed (reason)"; interpretation and applicability are always "not verified (F5)".
2. Knowledge API, `app/modules/knowledge/api.py`, included in `app/api/router.py`:
   - Read endpoints: source catalogue / detail / versions / status history; passages; search (modes, filters); requirements browser; evidence verify; original download.
   - Management endpoints: jobs, register an institution document upload.
   - Visibility: `kb.source.read` and `kb.requirement.read` use the global scope; institution content goes through `institutions_permitting` (`kb.institution.read`).
   - Management needs `kb.global.manage` or `kb.institution.manage`, then sets `kb_write`.
   - Original download: re-verify the SHA-256; serve as an attachment with nosniff and a sandbox CSP.
   - Audit management actions.
   - Embedding unavailable: semantic returns 503; keyword search still works.
3. `governance/api.py` `_grant`: deny platform-scoped roles. Frontend INSTITUTION_GRANTABLE: add knowledge_steward.
4. Dependency pinning:
   - Add to requirements: defusedxml, pdfplumber, pgvector.
   - New `requirements-embeddings.txt` for torch-cpu and sentence-transformers, with the index URL.
   - Update requirements.lock, scripts/setup.sh and pip-audit.
5. Tests:
   - Unit: textnorm, bm25/RRF, chunking, filetypes, xlsx, links parsing, policy global scope.
   - Integration, using the real documents, real PostgreSQL and real model:
     - Registry and versions immutable; checksum mismatch; duplicate ingest.
     - Interrupted retry (monkeypatch bm25.term_frequencies to raise mid-stage).
     - Malformed, macro, too-large, truncated and zip-bomb files.
     - Location accuracy; tokenizer limit and no truncation; footnote markers.
     - Requirement reconciliation; superseded handling; embedding dimensions/config.
     - Known-vector ordering; exact refs; evidence verification; nonexistent citations.
     - Cross-tenant RLS and search isolation; unauthorised modification.
     - Prompt-injection text kept as data; embedding unavailable; migration 0006 round-trip and model parity.
   - Update F2 tests that count roles/permissions if needed.
6. Benchmark:
   - Fixtures: `benchmarks/retrieval/` with at least 30 questions checked against the extracted text, covering all topics in the F3 prompt §14, including no-evidence questions.
   - Evaluator: Recall@k, MRR, nDCG for keyword vs semantic vs hybrid, plus latency and memory.
   - Calibrate the `weak_similarity` threshold from measured data.
   - Decide exact vs ANN from measured latency.
7. Frontend: knowledge workspace.
   - Screens: sources, source detail and provenance, versions and coverage warnings, ingestion jobs, requirements browser, search (modes and filters), evidence view, original download.
   - Vitest tests and a Playwright test.
8. Run ruff format and ruff check, then `scripts/test.sh all`.
9. Records:
   - Docs: F3_SCOPE_REGISTER.md, F3_DESIGN.md, DECISIONS, PROJECT_STATE, HANDOVER, CHECKPOINTS, TEST_STATUS, AGENTS.md (new commands, .data/, ~/EthicLens-Sources).
   - Evidence: `evidence/F3/` (kb_report.json, benchmark, labops_after).
   - Commit at the WP boundaries, then write the F3 report.
