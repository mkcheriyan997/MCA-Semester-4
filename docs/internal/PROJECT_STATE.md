# Project state

_Last updated: 2026-12-11 (Claude Code, Opus 5.5)_

**Current checkpoint: F3, versioned regulatory knowledge base and hybrid retrieval. Technically COMPLETE
(verified); awaiting user review before F4.** F4 (proposal processing) and F5 (ethical assessment) have NOT started.
Source coverage is **incomplete** (see below). Expert validation has **not** been performed.

## What exists
- **F1 foundation**: React/Vite/Tailwind frontend, FastAPI app, health, PostgreSQL 17 + pgvector, Mailpit,
  Ollama adapter behind `AIProvider`, scripts.
- **F2**: identity, governance, sessions, MFA, ENG-08 authorisation engine, RLS, append-only audit (see `F2_DESIGN.md`).
- **F3** (see `F3_DESIGN.md`, `F3_SCOPE_REGISTER.md`):
  - Migration `0006`: 15 `kb_*` tables with RLS, immutability and a job queue.
  - Roles `knowledge_steward` (institution) and `platform_knowledge_steward` (platform, CLI only).
  - Content-addressed store of originals in `.data/kb/`.
  - Sandboxed PDF/DOCX extraction (no OCR) with page-quality classification, printed-page labels and structure-aware chunking.
  - SA-4b import: 124 registry sources, 4,051 RTM rows, 274 functional requirements, 27 delta records, 24 blockers. All verbatim; nothing activated.
  - Requirement-to-passage linking.
  - Local embeddings (bge-small-en-v1.5, offline).
  - BM25, exact vector search and RRF hybrid retrieval, with exact references and an insufficient-evidence state.
  - Evidence verification (FR-AIA-05-R1 stages i–ii).
  - `/api/v1/kb` API.
  - Knowledge workspace UI.
  - Retrieval-development benchmark.
- Dev KB: 36 current versions, 1,868 passages, 1,856 embeddings.

## Source coverage (separate from technical completion)
- **Covered:**
  - NEG 2017: 185/187 pages.
  - Common Forms FSF-01…32 in PDF and DOCX.
  - The FullPDF bundle.
- **Not covered:**
  - SER 2026 (SRC-031): only 2/56 pages have a text layer, and printed pages 14–54 are scans. **OCR is not authorised.**
  - The FullWORD bundle: refused, 1,824 ActiveX parts.
  - The ICMR-hosted Common_Forms.pdf: DNS failure.
  - 120 other registry sources: metadata only.

## Not done / out of scope for F3
- Proposal extraction (F4).
- HEGEA applicability, interpretation and rules (F5).
- Change-notice tasks (F8).
- Expert-labelled benchmark (FR-AIA-14).
- OCR.
- Deployment hardening (F9).

## Blockers / dependencies
- OCR authorisation, or a text-layer edition of SER 2026.
- Qualified review of the source and requirement mapping before any rule activation.
- Expert labelling of the benchmark.
- Python upgrade to clear the pillow and filelock advisories (D40).
