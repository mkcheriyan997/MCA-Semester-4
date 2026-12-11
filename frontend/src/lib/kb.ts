// Knowledge-base API shapes (F3). Everything here is source text, provenance or ranking signal:
// never an interpretation, applicability decision, compliance claim or active rule.

export interface KbSourceBrief {
  id: string
  source_key: string
  register_id: string | null
  title: string
  issuing_authority: string | null
  authority_class: string
  authority_text: string | null
  baseline_status: string | null
  activation_status: string
  origin: string
  institution_specific: boolean
  has_ingested_version?: boolean
}

export interface KbCoverage {
  type: 'pdf' | 'docx'
  pages_total?: number
  pages_with_text?: number
  pages_needing_ocr_or_manual_reading?: number[]
  units_with_text?: number
  passages: number
  passages_needing_manual_verification: number
}

export interface KbVersion {
  id: string
  document_key: string
  document_title: string
  version_label: string
  sha256: string
  byte_size: number
  media_type: string
  original_filename: string
  retrieved_at: string | null
  retrieval_url: string | null
  retrieval_method: string | null
  lifecycle_status: string
  historical_sha256_match: boolean | null
  registered_at: string
  extraction: { run_id: string; extractor: string; extractor_version: string; chunker_version: string; finished_at: string; coverage: KbCoverage } | null
  coverage_warnings: string[]
  source?: KbSourceBrief
}

export interface KbDocumentView {
  id: string
  document_key: string
  title: string
  representation: string | null
  official_url: string | null
  acquisition_status: string
  acquisition_note: string | null
  versions: KbVersion[]
  coverage_warnings: string[]
}

export interface KbSourceDetail extends KbSourceBrief {
  official_url: string | null
  publication_info: string | null
  effective_info: string | null
  jurisdiction: string | null
  version_history: string | null
  superseded_provisions: string | null
  outstanding_questions: string | null
  notes: string | null
  documents: KbDocumentView[]
  status_history: { origin: string; batch: string | null; status: string | null; access_result: string | null; audit_status: string | null; recorded_at: string }[]
  notice: string
}

export interface KbPassage {
  passage_id: string
  passage_uid: string
  text: string
  text_kind: string
  content_trust: string
  text_sha256: string
  context: string
  kind: string
  clause_ref: string | null
  heading: string | null
  needs_manual_verification: boolean
  verification_reasons: string[]
  reference_markers: string[]
  location: {
    document_key: string
    document_title: string
    version_id: string
    version_label: string
    version_sha256: string
    lifecycle_status: string
    pdf_page_start: number | null
    pdf_page_end: number | null
    printed_page_start: string | null
    printed_page_end: string | null
    docx_location: string | null
  }
  source: { source_id: string; source_key: string; register_id: string | null; title: string; authority_class: string; baseline_status: string | null; activation_status: string; institution_specific: boolean }
  is_active_rule: false
  retrieval?: { mode: string; rank: number; keyword_rank: number | null; semantic_rank: number | null; bm25_score: number | null; cosine_similarity: number | null; rrf_score: number | null }
  duplicates?: { passage_id: string; document_key: string }[]
}

export interface KbExactMatch {
  match: 'clause_ref' | 'requirement_id'
  reference: string
  passage?: KbPassage | null
  requirement_found?: boolean
  link_status?: string | null
}

export interface KbSearchResult {
  mode: string
  query: string
  evidence_state: 'candidates' | 'weak_candidates' | 'no_candidates'
  items: KbPassage[]
  exact_matches: KbExactMatch[]
  visible_passages: number
  timings_ms: Record<string, number>
  notes: string[]
  score_note: string
  disclaimer: string
}

export interface KbStatus {
  passages_visible: number
  sources_visible: number
  semantic_available: boolean
  embedding_model: string | null
  can_read_requirements: boolean
  can_manage_global: boolean
  manageable_institutions: string[]
  readable_institutions: string[]
  known_coverage_limits: string[]
}

export interface KbRequirement {
  id: string
  req_id: string
  status_text: string
  record_kind: string
  obligation_type: string
  parent_req_id: string | null
  source_document_text: string
  source_resolution: string
  clause_ref: string | null
  printed_page: string | null
  pdf_page: string | null
  statement: string
  statement_kind: string
  link_status: string | null
  states: Record<string, string | null>
  is_active_rule: false
}

export interface KbRequirementDetail extends KbRequirement {
  located_passage: KbPassage | null
  link: { status: string; linker_version: string; detail: Record<string, unknown> } | null
  source: KbSourceBrief | null
  children: { req_id: string; record_kind: string }[]
  notice: string
}

export interface KbEvidenceResult {
  evidence_check: string
  fidelity: string
  citation_validity: string
  integrity: string
  location: { status: string; mismatched?: string[]; actual?: { pdf_pages: number[]; printed_pages: string[]; clause_ref: string | null } }
  interpretation: string
  applicability: string
  finding_status: string
}

export interface KbJob {
  id: string
  version_id: string
  document_key: string | null
  institution_id: string | null
  kind: string
  status: string
  attempts: number
  max_attempts: number
  error_code: string | null
  created_at: string
  finished_at: string | null
}

export const AUTHORITY_LABELS: Record<string, string> = {
  statutory: 'Statutory',
  regulatory: 'Regulatory',
  national_guideline: 'National guideline',
  advisory: 'Advisory',
  form_or_template: 'Form / template',
  judicial: 'Judicial',
  institutional: 'Institutional',
  unclassified: 'Unclassified',
}

export const LINK_STATUS_LABELS: Record<string, string> = {
  clause_located: 'Clause located',
  page_only: 'Page only',
  not_located: 'Not located',
  source_not_ingested: 'Source not ingested',
  no_location: 'No location given',
}

export function pageLabel(p: KbPassage): string {
  const l = p.location
  if (l.pdf_page_start == null) return l.docx_location ?? '—'
  const pdf = l.pdf_page_end && l.pdf_page_end !== l.pdf_page_start ? `${l.pdf_page_start}–${l.pdf_page_end}` : `${l.pdf_page_start}`
  return `PDF p. ${pdf}${l.printed_page_start ? ` (printed ${l.printed_page_start})` : ''}`
}
