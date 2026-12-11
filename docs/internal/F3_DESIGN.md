# F3 design: versioned knowledge base and hybrid retrieval

_2026-12-11 (Claude Code, Opus 5.5). Companion to `F3_SCOPE_REGISTER.md`. Decisions D31–D42 are in `DECISIONS.md`._

## 1. Boundaries
- F3 stores, versions, extracts and retrieves **source text**. It never interprets, applies, activates or
  scores compliance. Every passage and requirement record carries `is_active_rule: false`. All 126 sources are
  `activation_status = not_authorised`.
- Three kinds of text stay separate in the data, the API and the UI:
  - **official or institution source text**: verbatim and untrusted (`content_trust = untrusted_document_text`);
  - **baseline requirement statements**: SA-4b paraphrases (`statement_kind = baseline_paraphrase_not_source_text`);
  - **engineering signals**: ranks, link status and coverage. These are never probabilities.
- AI is not used for retrieval decisions. The only model is a local embedding model, reached through
  `app.ai.embeddings.EmbeddingProvider`. Ollama is not touched.

## 2. Data model (migration `0006`, owner role, frozen DDL)
15 tables:
- `kb_sources`: registry metadata and current baseline status.
- `kb_source_status_events`: status history, append-only.
- `kb_documents`, `kb_document_versions`: immutable once registered. A version stores its SHA-256, byte
  size, media type, retrieval provenance and lifecycle (`current` / `superseded`).
- `kb_extraction_runs`, `kb_units` (raw page or paragraph units), `kb_passages` (chunks with location and
  checksum), `kb_embedding_configs`, `kb_embeddings` (`vector(384)`).
- `kb_imports`, `kb_requirements` (RTM rows), `kb_functional_requirements`, `kb_requirement_links`,
  `kb_delta_records`.
- `kb_ingest_jobs`: queue with leases, claimed through `kb_claim_job()`.

Rules on these tables:
- **RLS** on every table:
  - Global rows (`institution_id IS NULL`) can be read in any authenticated context.
  - Institution rows can be read only when the institution is in `ethiclens.tenant_ids`.
  - Writes need `ethiclens.kb_write` = `global` (platform knowledge stewards and CLI workers) or `tenant` (an institution steward in that tenant).
- **Immutability triggers** protect versions, units, passages, embeddings and imports. The only permitted change is the lifecycle step from current to superseded.
- **Grants:** the runtime role `ethiclens_app` has no DELETE and does not bypass RLS.
- **Roles:**
  - `knowledge_steward` is an institution role, grantable by the institution admin.
  - `platform_knowledge_steward` is a platform role, granted only by the CLI `grant-platform-role`. The governance API refuses every platform-scoped role (`_grant` guard).

## 3. Storage of originals
Originals live in a content-addressed store at `.data/kb/originals/<sha[:2]>/<sha>` (gitignored). Files are
written read-only (0444), and the SHA-256 is checked again on every read.

When the checksum does not match:
- ingestion is refused;
- download returns `409 checksum_mismatch` and writes a security-log entry.

The reference files in `~/EthicLens-References` and the acquired files in `~/EthicLens-Sources` are never
modified; they are copied into the store.

## 4. Ingestion pipeline (`ingest.py`, `extract/`)
1. **Register:** compute the SHA-256 and compare it with the recorded historical checksum where one exists. The same bytes give the same version (idempotent).
2. **Detect the file type** by signature. Refused inputs:
   - legacy OLE, macro-enabled OOXML, encrypted PDF;
   - archives with more than 2,000 parts, or `[Content_Types].xml` over 1 MB;
   - files over the size limit;
   - zip bombs, detected from the uncompressed size.
3. **Extract in a child process** under rlimits: 2 GB address space, 300 s CPU, 360 s wall time.
   - PDFs use pdfplumber/pdfminer (`pdf-extract-2`) with page-level quality classification: ok, low quality, scanned image, vector outlines without a text layer. Printed page labels are validated against the PDF page sequence. There is no OCR.
   - DOCX uses defusedxml (`docx-extract-1`), with paragraph and table locations.
4. **Chunk** (`struct-chunk-1`): passages follow clause, Box and Table structure.
   - Long provisions are split into a parent and its parts, all within the 512-token limit. The token check uses the model tokenizer, and nothing is truncated.
   - Reference markers (footnote digits) are recorded separately, so they never enter verified text.
   - Each passage is stored with its unit segments, so its text can be re-derived exactly.
5. **Embed** each passage, except split parents, which are represented by their parts. Input is title + context + text, and the vectors are normalised.
6. **Run the stages as jobs**: extract, then embed. Each stage runs in one transaction under a lease. An interrupted stage rolls back completely, and the retry finishes the job (tested).
7. **Link requirements** (`kb-link`): each RTM row's source resolution, clause and page are matched against passages. The result is `clause_located`, `page_only`, `not_located`, `source_not_ingested` or `no_location`. The paraphrased wording is never compared.

## 5. Retrieval (`search.py`, `bm25.py`)
- **Visibility before ranking.** Candidates are drawn only from passages that are:
  - in the latest successful extraction run;
  - in the lifecycle the caller requested;
  - global, or in an institution returned by `policy.institutions_permitting(kb.institution.read)`.
  RLS applies again underneath.
- **Keyword:** BM25 (k1 = 1.2, b = 0.75) over the `kbtok-1` tokenizer. The tokenizer (on top of `textnorm-1`) keeps clause numbers and Box/Table/Annex labels as single tokens, folds case, and uses a conservative suffix stemmer. Its stop list holds only 34 function words; modal and negation words such as must, shall, may and not are kept. The index is built in memory per corpus version, in about 40 ms.
- **Semantic:** exact cosine search over pgvector. With 1,856 vectors an exact scan takes about 9 ms (p50), so no ANN index is built (D36).
- **Hybrid:** Reciprocal Rank Fusion (k = 60) over the top 50 candidates from each mode. Duplicates are found by `text_sha256` (the forms exist in both PDF and DOCX) and listed as `duplicates`, not repeated.
- **Exact references:** clause numbers, Box/Table labels and requirement IDs in the query are resolved separately from ranking. Requirement IDs are resolved only for callers with `kb.requirement.read`.
- **Evidence state:**
  - `no_candidates`;
  - `weak_candidates`: best cosine below 0.60 **and** no top-5 passage shares two or more query tokens (D37);
  - otherwise `candidates`.
  A weak or empty result shows "Insufficient evidence".
- **When the embedding model is unavailable,** semantic and hybrid search return `503 embedding_unavailable`. Keyword search, browsing and evidence checks keep working.

## 6. Evidence verification (`evidence.py`, FR-AIA-05-R1 stages i–ii)
Inputs are the passage ID or UID, the quote, and optionally the claimed PDF page, printed page and clause. Checks run in order:
1. **Integrity:** re-derive the passage from its units and compare the SHA-256.
2. **Fidelity:** exact, normalised (whitespace, quotes, dashes, hyphenation) or not found. The matched span is mapped back to its units.
3. **Location:** the claimed pages and clause are compared with the pages the span actually covers.
4. **Citation validity:** current, superseded, draft, unverified or missing. A newer extraction run makes the citation "superseded extraction run".

The verdict is either `Evidence verified` or `Failed (<first reason>)`. `interpretation` and `applicability` are always
`not verified (F5)`, and `finding_status` says that the finding is not verified. A citation to institution content the caller
cannot read is answered exactly as a citation that does not exist.

## 7. API (`/api/v1/kb`, `app/modules/knowledge/api.py`)
**Read endpoints** (`kb.source.read`, global scope):
- `GET /status`
- `GET /sources`, `/sources/{id}`
- `GET /versions/{id}`, `/versions/{id}/passages`, `/passages/{id}`
- `GET /versions/{id}/original`: an attachment, served with `nosniff`, `CSP sandbox; default-src 'none'`, `no-store` and `X-Original-SHA256`. Downloads of institution documents are audited.
- `POST /search`
- `POST /evidence/verify`

**Requirement endpoints** (`kb.requirement.read`): `GET /requirements`, `/requirements/{req_id}`, `/delta-records`.

**Management endpoints:**
- `GET /jobs`
- `POST /versions/{id}/jobs`: global versions need `kb.global.manage`; institution versions need `kb.institution.manage` in that institution.
- `POST /institutions/{id}/documents`: raw body, signature-checked, size-limited. Rejected uploads are audited.
- Denials are audited. Management of a version or institution outside the caller's scope returns 404, the same answer as for something that does not exist. Management actions are written to the governance audit trail. Document content, prompts and queries are never logged.

## 8. Frontend (`src/pages/app/Knowledge.tsx`)
The workspace is reached from the "Knowledge base" navigation, which is built from server permissions. Screens:
- **Search:** mode, version status, authority class, and whether to include institution documents. Shows exact matches, requirement IDs, candidate passages with their location and lifecycle badges, the manual-verification flag, "not an active rule", the quotation check, the coverage-limit banner, and the insufficient-evidence and semantic-unavailable states.
- **Source catalogue** and **source detail:** provenance, registry fields, documents and versions with coverage warnings, missing-document warnings, status history and download of the verified original.
- **Version passage browser.**
- **Requirement baseline** list and detail: the paraphrase is labelled, separate from the located source text.
- **Ingestion:** jobs, and institution document registration.

Retrieved text is rendered only as text nodes. No chatbot, generated answers or percentage scores exist anywhere.

## 9. Embedding model
- `BAAI/bge-small-en-v1.5`, revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, MIT licence.
- 384 dimensions, CLS pooling, normalised, 512 tokens, with the query instruction prefix.
- Runs on CPU with 4 threads, offline (`HF_HUB_OFFLINE`). Weights are SHA-256-verified against `MANIFEST.json` in `.data/models/`.
- The config key, including the weights hash, is stored with every embedding. A different key never mixes with existing vectors.
- Measured:
  - 40.3 passages/s to embed;
  - 6.4 ms p50 per query embedding;
  - 1.9 s to load the model and answer the first query;
  - 1.1 GB peak RSS for the benchmark process;
  - 2.0 GB peak RSS for the full ingest, including the extraction child.

## 10. Known limitations
- No OCR: SER 2026 is effectively not covered (scope register).
- The weak-evidence rule does not flag two of the five negative questions (D37).
- The benchmark is engineer-written, not expert-labelled.
- The BM25 index is rebuilt per process. Fine at the current size; revisit above roughly 100k passages.
- pillow and filelock have advisories with no fix available on Python 3.10 (D40).
