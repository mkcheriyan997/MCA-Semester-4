# F3 scope register: versioned regulatory knowledge base and hybrid retrieval

_Created 2026-12-11 (Claude Code, Opus 5.5). IDs, texts, S0–S3 allocations and plan statuses are quoted from
`~/EthicLens-References/02_Requirements/EthicLens_Implementation_Allocation_v1.csv` (read-only). No ID was
invented, and no allocation was changed. The allocation CSV still lists every row below as "Not started; scope
retained; review acceptance criteria before coding". This register records engineering progress only. It does
not change that plan status._

**How to read this register.** "Implemented" means an engineering control exists in this development build and
has automated tests. It does **not** mean the requirement is validated, and it does not mean EthicLens complies
with any guideline or law. Every source-derived rule stays inactive (`activation_status = not_authorised` on all
126 sources) until a qualified reviewer validates it and the institution decides to activate it. Retrieval
returns candidate source passages. It never returns an answer, an applicability decision or a finding.

Status: **I** implemented for F3 scope · **P** partial (named parts deferred) · **D** deferred to a later checkpoint.

## Knowledge base and source status (M15)

| ID (alloc.) | What the source asks (abridged) | F3 status | What exists / what is deferred | Evidence | Activation dependency |
|---|---|---|---|---|---|
| FR-KB-01 (M15, S0) | KB entry per source provision: citation, version, status (current/superseded/draft/unverified), effective dates, linked requirement IDs; guidance-only entries as reviewer references. Acceptance: a superseded provision cannot be cited as an active rule | **P** | Immutable versioned sources, documents, versions and passages, with citation (clause/Box/Table, PDF page and printed page) and lifecycle status. RTM requirement records are linked to passages (1,294 clause_located). Every passage carries `is_active_rule: false`. Evidence verification reports a superseded citation as `Failed (citation not current)`. Effective dates are reproduced from the registry text but not parsed. No rule engine exists (F5). | `test_f3_knowledge.py` (`test_institution_document_lifecycle_and_isolation` – supersession and superseded citation; `test_evidence_verification`; `test_requirement_import_and_reconciliation`), `test_kb_units.py` | Qualified review of the source and requirement mapping, then an institutional activation decision |
| FR-SRC-01 (M15, S0) | Single authoritative current source-status register, one row per Source_Register ID, with a separate history view and the defined status states | **P** | The 124 Source_Status_Current rows are imported verbatim as the current baseline status, plus 415 history rows as `kb_source_status_events`. The UI shows the current status and the history separately. Three values outside the taxonomy (SRC-112/117/126, "Accessed — not extracted") are kept verbatim with baseline_status NULL, not remapped. EthicLens does not yet derive gate statuses (F5). | `kb_report.json` (`sources`), `test_registry_keeps_baseline_verbatim_and_activates_nothing`, Playwright `source detail shows provenance…` | Owner of Source_Status_Current; decision on the 3 out-of-taxonomy values |
| FR-EXT-01 (M15, S0) | External dependency register linked to requirement IDs; rules depending on an unverified external instrument are labelled "dependent — unverified" | **D** | Delta records (22 new provisional, 5 proposed source updates, 24 blockers) are imported and readable at `/kb/delta-records` but are not applied. No rule is active, so there is nothing yet to label. | `kb_report.json` (`delta_records`) | F5 rule model |
| FR-TRN-07 (M15, S0) | Guideline-change notice: acknowledgement task to members when the KB gets a new or changed source | **D** | New versions are recorded immutably, and the superseded version stays readable. Tasks and notifications belong to later checkpoints. | — | F8 workflows |
| FR-GCK-01/02 (M15, S0) | Guideline-check engine and check catalogue | **D** | None in F3. `search.linked_evidence()` gives F5 a provider-independent way to fetch candidate passages by requirement ID. | — | F5 |

## Evidence, provenance and AI governance (M05, M03, M19)

| ID (alloc.) | What the source asks (abridged) | F3 status | What exists / what is deferred | Evidence | Activation dependency |
|---|---|---|---|---|---|
| FR-AIA-05-R1 (M05, S1) | Verification separates (i) evidence fidelity, (ii) citation validity, (iii) interpretation check, (iv) applicability consistency. Passing (i) alone never marks a finding verified | **P** (i, ii) | `evidence.py` re-derives the passage text from its stored units and compares the SHA-256. It reports fidelity (exact / normalised / not_found), citation validity (current / superseded / draft / unverified / missing) and location validity separately. The only verdicts are "Evidence verified" and "Failed (reason)". Interpretation and applicability are always "not verified (F5)", and `finding_status` states the finding is not verified. Stages (iii) and (iv) are F5. | Benchmark: 46/46 expected quotes verified, 135/135 negative controls failed, 105/105 result citations verified. `test_evidence_verification`, `test_evidence_verification`, `test_evidence_verdict_vocabulary`, `test_every_passage_rederives_from_raw_units`, Vitest `verifies a quotation and never labels the finding verified` | F5 stages (iii) and (iv); qualified review |
| FR-AIA-09-R1 (M05, S1) | Provenance: model id, versions, KB source versions, evidence hash | **P** | Each passage stores its version SHA-256, extractor and chunker version, pipeline-salted passage UID and text SHA-256. The embedding config key pins the model repo, revision, weights SHA-256, pooling, normalisation, max tokens and query instruction. Re-ingesting the same bytes is idempotent. Finding provenance is F5. | `test_duplicate_registration_and_reingest_are_idempotent`, `test_embedding_configuration_and_dimensions`, `test_embedding_config_key_changes_with_model_parameters`, `kb_report.json` (`embedding_configs`) | F5 |
| FR-AIG-02 (M05, S1) | Every AI finding carries a clause ID and evidence quote with document and page; non-matching quotes are suppressed and logged | **P** | The quote/location check exists (FR-AIA-05-R1 above). F3 produces no AI findings, so nothing yet needs suppressing. | as above | F5 |
| FR-ELG-05 (M03, S1) | Unverifiable quotes or citation failures quarantine the output | **P** | The failure reason is machine-readable (`Failed (quote not found)`, `(citation not current)`, `(location mismatch)`, `(checksum mismatch)`, …). Quarantine of AI output is F5. | `test_evidence_verification` | F5 |
| FR-AIA-14, FR-ELG-02, FR-TST-02 (M05/M03/M19, S0–S1) | Labelled, versioned benchmark with expert labels, held out, approved; release blocked below threshold | **P** (engineering only) | `benchmarks/retrieval/`: a 40-question **retrieval-development** fixture, versioned, written by the engineer from extracted text. It is **not** expert-labelled, not held out and not approved, so it cannot serve as the FR-AIA-14 benchmark or a release gate. | `evidence/F3/benchmark.json`, `benchmarks/retrieval/README.md` | Two independent expert labellers, an AI governance committee and institutional thresholds |
| FR-ELG-07 (M03, S1) | Controlled updates to model, prompt or KB with change control and rollback | **P** | KB content is versioned and immutable: a new version supersedes, it never overwrites. The embedding model is pinned by revision and weight hash, with no runtime downloads. A change-control workflow is not implemented. | migration 0006 immutability triggers; `test_versions_and_content_are_immutable` | AI governance process |
| FR-TST-01 (M19, S0) | Continuous test infrastructure linked to requirement IDs | **P** | `scripts/test.sh all` covers unit, integration, Vitest and Playwright. CI is defined but not executed. | `TEST_STATUS.md` | — |

## Security and institution documents (M01, M02)

| ID (alloc.) | What the source asks (abridged) | F3 status | What exists / what is deferred | Evidence | Activation dependency |
|---|---|---|---|---|---|
| FR-SEC-01 (M01, S0) | Context-aware output encoding of document-derived content; payloads render as literal text | **I** (KB views) | Passage text is rendered only as React text nodes (ESLint bans raw-HTML sinks). The API marks it `content_trust: untrusted_document_text`. Original files are served as attachments with `nosniff` and `CSP: sandbox; default-src 'none'`. A prompt-injection string stays data in the database, the API and the UI. | Vitest `treats retrieved text as data…`, `test_institution_document_lifecycle_and_isolation` (injection text as data), `test_source_catalogue_detail_and_original_download`, `test_original_with_checksum_mismatch_is_withheld` | Qualified security review |
| FR-ECG-02 / FR-ECG-03 (M02, S1) | SOP register and institutional policy register: versioned, with effective dates and owners | **P** (storage and retrieval only) | `knowledge_steward` can register institution documents (PDF/DOCX, signature-checked, size-limited, macro and legacy formats refused) as immutable versions in the institution's tenant. Other institutions cannot see them (RLS plus `institutions_permitting`). Distribution, acknowledgement and dashboards are F8. | `test_institution_document_lifecycle_and_isolation`, `test_unsafe_uploads_are_refused_and_audited`, `test_oversize_and_zip_bomb_uploads` | F8; institutional SOP owners |
| ENG-08 / DSEC-01 (from F2) | Deny-by-default RBAC with audited denials | **I** (KB) | New permissions: `kb.source.read`, `kb.requirement.read`, `kb.institution.read` (global or tenant scope), `kb.institution.manage`, `kb.global.manage`. Platform-scoped roles cannot be granted through the API (`_grant` guard); `platform_knowledge_steward` is granted only by the CLI. Admins get no KB management. | `test_unauthenticated_and_roleless_access_denied`, `test_requirements_browser_is_permissioned_and_labelled`, `test_management_is_permissioned`, `test_runtime_role_cannot_write_without_kb_write_mode`, `test_platform_scoped_roles_cannot_be_granted_via_api` | As in F2 |

## Source coverage (separate from technical completion)

| Source | Coverage in F3 | Blocker |
|---|---|---|
| ICMR National Ethical Guidelines 2017 | 185/187 pages with text; 924 passages (727 provisions, 56 boxes, 19 tables, 38 references); 92 flagged for manual verification (tables, boxes, split provisions). Pages 1, 11, 12 and 187 need manual reading (cover, image pages, back cover) | — |
| ICMR 2026 single-ethics-review operational guidelines (SRC-031) | **2 of 56 pages** with a text layer (5 passages). 30 pages are image scans and 19 are vector-outlined glyphs with no text layer. Printed pages 14–54 are not covered | **OCR is not authorised.** Read the original. 280 RTM rows pointing here are `not_located` |
| Common Forms FSF-01…32 (PDF + DOCX) | All 32 ingested and byte-identical to the per-form portal files; 939 passages | — |
| Common Forms FullPDF bundle | Ingested (38 pages, 66 passages) | — |
| Common Forms FullWORD bundle | **Refused**: 2,471 zip parts, including 1,824 ActiveX parts, exceed the 2,000-part guard | None (the per-form DOCX files cover the content) |
| ICMR-hosted Common_Forms.pdf (main.icmr.nic.in) | **Not acquired**: DNS resolution failed (two attempts, 2026-12-09). Not substituted | Retry when the host resolves |
| SRC-031 FAQ (15 pp.) | Metadata only; not in the starter package | Outside the mandatory core collection |
| Other 120 registry sources | Registry metadata and status only; no text | 2,323 RTM rows `source_not_ingested` |

Expert validation: **none** has been performed. The benchmark questions, the link statuses and the manual-verification flags all await qualified review.
