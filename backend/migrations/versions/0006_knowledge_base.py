"""F3: versioned knowledge base - source registry, ingestion, passages, embeddings, requirements.

* 15 kb_* tables (DDL frozen from the F3 models; model parity is tested).
* Visibility: ``institution_id IS NULL`` = globally available official content readable by any
  authenticated session; institution rows are isolated with the F2 tenant GUCs. Writes need the
  transaction-local ``ethiclens.kb_write`` mode set by the application only after authorisation:
  'global' for official content, 'tenant' for the caller's own institution.
* Immutability: units, passages, embeddings, imports, requirement/delta/link records and status
  history reject UPDATE/DELETE/TRUNCATE; document versions and extraction runs allow only their
  guarded lifecycle transitions. The runtime role has no DELETE on any kb table.
* ``kb_sources.activation_status`` is constrained to 'not_authorised': no rule activation in F3.
* Permission scope 'global' (globally available content; no appointment/assignment needed) and
  two proposed software roles from the SA-4b stakeholder register "Knowledge steward (software)":
  ``knowledge_steward`` (institution) and ``platform_knowledge_steward`` (platform corpus).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-09
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

APP = "ethiclens_app"

DDL = [
    'CREATE TABLE kb_embedding_configs (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tconfig_key VARCHAR(160) NOT NULL, \n\tprovider VARCHAR(64) NOT NULL, \n\tmodel_repo VARCHAR(128) NOT NULL, \n\trevision VARCHAR(64) NOT NULL, \n\tdimensions INTEGER NOT NULL, \n\tnormalize BOOLEAN NOT NULL, \n\tpooling VARCHAR(16) NOT NULL, \n\tmax_seq_length INTEGER NOT NULL, \n\tquery_instruction TEXT NOT NULL, \n\tweights_sha256 VARCHAR(64) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_embedding_configs PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_embedding_configs_config_key UNIQUE (config_key)\n)',
    "CREATE TABLE kb_imports (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tdataset VARCHAR(64) NOT NULL, \n\tsource_file TEXT NOT NULL, \n\tsource_sha256 VARCHAR(64) NOT NULL, \n\tsheet VARCHAR(64), \n\timporter_version VARCHAR(32) NOT NULL, \n\trow_count INTEGER NOT NULL, \n\tsummary JSONB DEFAULT '{}'::jsonb NOT NULL, \n\timported_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_imports PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_imports_dataset_source_sha256_importer_version UNIQUE (dataset, source_sha256, importer_version)\n)",
    'CREATE TABLE kb_functional_requirements (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\timport_id UUID NOT NULL, \n\tfr_id VARCHAR(32) NOT NULL, \n\tarea TEXT, \n\trequirement TEXT NOT NULL, \n\tbasis TEXT, \n\tbasis_type TEXT, \n\tacceptance TEXT, \n\tstatus_latest TEXT, \n\tdisposition TEXT, \n\timplementation_status TEXT, \n\tallocation TEXT, \n\texternal_dependencies TEXT, \n\traw JSONB NOT NULL, \n\tCONSTRAINT pk_kb_functional_requirements PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_functional_requirements_import_id_fr_id UNIQUE (import_id, fr_id), \n\tCONSTRAINT fk_kb_functional_requirements_import_id_kb_imports FOREIGN KEY(import_id) REFERENCES kb_imports (id) ON DELETE RESTRICT\n)',
    'CREATE INDEX ix_kb_functional_requirements_fr_id ON kb_functional_requirements (fr_id)',
    'CREATE INDEX ix_kb_functional_requirements_import_id ON kb_functional_requirements (import_id)',
    "CREATE TABLE kb_sources (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tsource_key VARCHAR(80) NOT NULL, \n\tregister_id VARCHAR(16), \n\tparent_id UUID, \n\tinstitution_id UUID, \n\torigin VARCHAR(24) NOT NULL, \n\ttitle TEXT NOT NULL, \n\tissuing_authority TEXT, \n\tofficial_url TEXT, \n\tpublication_info TEXT, \n\teffective_info TEXT, \n\tjurisdiction TEXT, \n\tversion_history TEXT, \n\tauthority_class VARCHAR(24) NOT NULL, \n\tauthority_text TEXT, \n\text_group VARCHAR(32), \n\tapplicable_categories TEXT, \n\tapplicability_conditions TEXT, \n\tsuperseded_provisions TEXT, \n\trelated_requirement_ids TEXT, \n\toutstanding_questions TEXT, \n\tbaseline_status VARCHAR(64), \n\tbaseline_status_detail JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tactivation_status VARCHAR(24) DEFAULT 'not_authorised' NOT NULL, \n\tnotes TEXT, \n\traw JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_sources PRIMARY KEY (id), \n\tCONSTRAINT ck_kb_sources_authority_class CHECK (authority_class IN ('statutory', 'regulatory', 'national_guideline', 'advisory', 'form_or_template', 'judicial', 'institutional', 'unclassified')), \n\tCONSTRAINT ck_kb_sources_no_activation_in_f3 CHECK (activation_status = 'not_authorised'), \n\tCONSTRAINT ck_kb_sources_origin CHECK (origin IN ('source_register','core_local','acquired_local','institution')), \n\tCONSTRAINT ck_kb_sources_baseline_status CHECK (baseline_status IS NULL OR baseline_status IN ('Not accessed', 'Inaccessible', 'Located only (not retrieved/read)', 'Accessed — extraction pending', 'Partially extracted', 'Extracted — applicability unresolved', 'Extracted — interpretation awaiting expert review', 'Rule awaiting implementation and testing', 'Rule authorised for activation', 'Draft / non-operative (recorded only)', 'Historical / superseded (recorded only)', 'Duplicate record')), \n\tCONSTRAINT uq_kb_sources_source_key UNIQUE (source_key), \n\tCONSTRAINT uq_kb_sources_register_id UNIQUE (register_id), \n\tCONSTRAINT fk_kb_sources_parent_id_kb_sources FOREIGN KEY(parent_id) REFERENCES kb_sources (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_sources_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_sources_institution_id ON kb_sources (institution_id)',
    "CREATE TABLE kb_delta_records (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\timport_id UUID NOT NULL, \n\tdataset VARCHAR(64) NOT NULL, \n\trecord_id VARCHAR(48) NOT NULL, \n\toperation VARCHAR(16) NOT NULL, \n\tsource_ref TEXT, \n\tsource_id UUID, \n\tsummary TEXT, \n\texisting_refs TEXT, \n\texisting_refs_resolved JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tverification_status TEXT, \n\treconciliation VARCHAR(32) NOT NULL, \n\traw JSONB NOT NULL, \n\tCONSTRAINT pk_kb_delta_records PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_delta_records_import_id_record_id_operation UNIQUE (import_id, record_id, operation), \n\tCONSTRAINT ck_kb_delta_records_reconciliation CHECK (reconciliation IN ('new_provisional','source_update_proposed','blocker_open','already_in_baseline')), \n\tCONSTRAINT fk_kb_delta_records_import_id_kb_imports FOREIGN KEY(import_id) REFERENCES kb_imports (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_delta_records_source_id_kb_sources FOREIGN KEY(source_id) REFERENCES kb_sources (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_delta_records_import_id ON kb_delta_records (import_id)',
    "CREATE TABLE kb_documents (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tsource_id UUID NOT NULL, \n\tinstitution_id UUID, \n\tdocument_key VARCHAR(96) NOT NULL, \n\ttitle TEXT NOT NULL, \n\tform_key VARCHAR(16), \n\trepresentation VARCHAR(8), \n\thistorical_ref TEXT, \n\tofficial_url TEXT, \n\tacquisition_status VARCHAR(16) NOT NULL, \n\tacquisition_note TEXT, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_documents PRIMARY KEY (id), \n\tCONSTRAINT ck_kb_documents_acquisition CHECK (acquisition_status IN ('acquired','not_acquired','inaccessible','metadata_only')), \n\tCONSTRAINT fk_kb_documents_source_id_kb_sources FOREIGN KEY(source_id) REFERENCES kb_sources (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_documents_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT, \n\tCONSTRAINT uq_kb_documents_document_key UNIQUE (document_key)\n)",
    'CREATE INDEX ix_kb_documents_institution_id ON kb_documents (institution_id)',
    'CREATE INDEX ix_kb_documents_source_id ON kb_documents (source_id)',
    "CREATE TABLE kb_requirements (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\timport_id UUID NOT NULL, \n\trow_number INTEGER NOT NULL, \n\treq_id VARCHAR(32) NOT NULL, \n\tstatus_text TEXT NOT NULL, \n\trecord_kind VARCHAR(16) NOT NULL, \n\tobligation_type VARCHAR(48) NOT NULL, \n\tparent_req_id VARCHAR(32), \n\tsuperseded_by_text TEXT, \n\tsource_document_text TEXT NOT NULL, \n\tsource_id UUID, \n\tsource_resolution VARCHAR(24) NOT NULL, \n\tclause_ref TEXT, \n\tprinted_page TEXT, \n\tpdf_page TEXT, \n\tstatement TEXT NOT NULL, \n\tmodal_verb TEXT, \n\tclassification TEXT, \n\tnormative_strength TEXT, \n\tapplicability TEXT, \n\texceptions TEXT, \n\tresponsible TEXT, \n\tauthorising_authority TEXT, \n\tlegal_authority TEXT, \n\texternal_dependency TEXT, \n\tenforcement_level TEXT, \n\topen_questions TEXT, \n\trelated_ids TEXT, \n\tadded_in TEXT, \n\tstate_extraction TEXT, \n\tstate_interpretation TEXT, \n\tstate_expert_validation TEXT, \n\tstate_implementation TEXT, \n\tstate_testing TEXT, \n\tstate_activation TEXT, \n\traw JSONB NOT NULL, \n\tCONSTRAINT pk_kb_requirements PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_requirements_import_id_req_id UNIQUE (import_id, req_id), \n\tCONSTRAINT ck_kb_requirements_record_kind CHECK (record_kind IN ('parent','atomic_child','requirement','superseded')), \n\tCONSTRAINT fk_kb_requirements_import_id_kb_imports FOREIGN KEY(import_id) REFERENCES kb_imports (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_requirements_source_id_kb_sources FOREIGN KEY(source_id) REFERENCES kb_sources (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_requirements_import_id ON kb_requirements (import_id)',
    'CREATE INDEX ix_kb_requirements_parent_req_id ON kb_requirements (parent_req_id)',
    'CREATE INDEX ix_kb_requirements_req_id ON kb_requirements (req_id)',
    'CREATE INDEX ix_kb_requirements_source_id ON kb_requirements (source_id)',
    "CREATE TABLE kb_source_status_events (\n\tid BIGSERIAL NOT NULL, \n\tsource_id UUID NOT NULL, \n\tinstitution_id UUID, \n\torigin VARCHAR(64) NOT NULL, \n\tbatch TEXT, \n\tstatus TEXT, \n\taccess_result TEXT, \n\taudit_status TEXT, \n\tdetail JSONB DEFAULT '{}'::jsonb NOT NULL, \n\trecorded_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_source_status_events PRIMARY KEY (id), \n\tCONSTRAINT fk_kb_source_status_events_source_id_kb_sources FOREIGN KEY(source_id) REFERENCES kb_sources (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_source_status_events_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_source_status_events_institution_id ON kb_source_status_events (institution_id)',
    'CREATE INDEX ix_kb_source_status_events_source_id ON kb_source_status_events (source_id)',
    "CREATE TABLE kb_document_versions (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tdocument_id UUID NOT NULL, \n\tinstitution_id UUID, \n\tversion_label TEXT NOT NULL, \n\tsha256 VARCHAR(64) NOT NULL, \n\tbyte_size BIGINT NOT NULL, \n\tmedia_type VARCHAR(96) NOT NULL, \n\toriginal_filename TEXT NOT NULL, \n\tretrieved_at TIMESTAMP WITH TIME ZONE, \n\tretrieval_url TEXT, \n\tretrieval_method TEXT, \n\tacquisition_record JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tpublication_info TEXT, \n\teffective_info TEXT, \n\tlifecycle_status VARCHAR(16) NOT NULL, \n\tsupersedes_version_id UUID, \n\thistorical_sha256 VARCHAR(64), \n\thistorical_sha256_match BOOLEAN, \n\tregistered_by UUID, \n\tregistered_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_document_versions PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_document_versions_document_id_sha256 UNIQUE (document_id, sha256), \n\tCONSTRAINT ck_kb_document_versions_lifecycle CHECK (lifecycle_status IN ('current','superseded','draft','unverified','historical')), \n\tCONSTRAINT ck_kb_document_versions_sha256_hex CHECK (sha256 ~ '^[0-9a-f]{64}$'), \n\tCONSTRAINT ck_kb_document_versions_media_type CHECK (media_type IN ('application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document')), \n\tCONSTRAINT fk_kb_document_versions_document_id_kb_documents FOREIGN KEY(document_id) REFERENCES kb_documents (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_document_versions_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_document_versions_supersedes_version_id_kb_docume_aa33 FOREIGN KEY(supersedes_version_id) REFERENCES kb_document_versions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_document_versions_registered_by_users FOREIGN KEY(registered_by) REFERENCES users (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_document_versions_document_id ON kb_document_versions (document_id)',
    'CREATE INDEX ix_kb_document_versions_institution_id ON kb_document_versions (institution_id)',
    'CREATE INDEX ix_kb_document_versions_sha256 ON kb_document_versions (sha256)',
    "CREATE TABLE kb_extraction_runs (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tversion_id UUID NOT NULL, \n\tinstitution_id UUID, \n\tpipeline_key VARCHAR(64) NOT NULL, \n\textractor VARCHAR(64) NOT NULL, \n\textractor_version VARCHAR(32) NOT NULL, \n\tchunker_version VARCHAR(32) NOT NULL, \n\tparams JSONB NOT NULL, \n\tstatus VARCHAR(16) NOT NULL, \n\tcoverage JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tdocument_info JSONB DEFAULT '{}'::jsonb NOT NULL, \n\traw_sha256 VARCHAR(64), \n\terror_code VARCHAR(48), \n\tstarted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tfinished_at TIMESTAMP WITH TIME ZONE, \n\tCONSTRAINT pk_kb_extraction_runs PRIMARY KEY (id), \n\tCONSTRAINT ck_kb_extraction_runs_status CHECK (status IN ('running','succeeded','failed')), \n\tCONSTRAINT fk_kb_extraction_runs_version_id_kb_document_versions FOREIGN KEY(version_id) REFERENCES kb_document_versions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_extraction_runs_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_extraction_runs_institution_id ON kb_extraction_runs (institution_id)',
    'CREATE INDEX ix_kb_extraction_runs_version_id ON kb_extraction_runs (version_id)',
    "CREATE UNIQUE INDEX uq_kb_extraction_runs_succeeded ON kb_extraction_runs (version_id, pipeline_key) WHERE status = 'succeeded'",
    "CREATE TABLE kb_ingest_jobs (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tinstitution_id UUID, \n\tversion_id UUID NOT NULL, \n\tkind VARCHAR(16) NOT NULL, \n\tstatus VARCHAR(16) DEFAULT 'queued' NOT NULL, \n\tstage VARCHAR(32), \n\tattempts INTEGER DEFAULT '0' NOT NULL, \n\tmax_attempts INTEGER DEFAULT '3' NOT NULL, \n\tlease_owner VARCHAR(64), \n\tlease_expires_at TIMESTAMP WITH TIME ZONE, \n\tresult JSONB DEFAULT '{}'::jsonb NOT NULL, \n\terror_code VARCHAR(48), \n\terror_message VARCHAR(300), \n\tcreated_by UUID, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tfinished_at TIMESTAMP WITH TIME ZONE, \n\tCONSTRAINT pk_kb_ingest_jobs PRIMARY KEY (id), \n\tCONSTRAINT ck_kb_ingest_jobs_status CHECK (status IN ('queued','running','succeeded','failed','cancelled')), \n\tCONSTRAINT ck_kb_ingest_jobs_kind CHECK (kind IN ('extract_index','embed')), \n\tCONSTRAINT fk_kb_ingest_jobs_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_ingest_jobs_version_id_kb_document_versions FOREIGN KEY(version_id) REFERENCES kb_document_versions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_ingest_jobs_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_ingest_jobs_institution_id ON kb_ingest_jobs (institution_id)',
    'CREATE INDEX ix_kb_ingest_jobs_version_id ON kb_ingest_jobs (version_id)',
    "CREATE UNIQUE INDEX uq_kb_ingest_jobs_active ON kb_ingest_jobs (version_id, kind) WHERE status IN ('queued','running')",
    "CREATE TABLE kb_passages (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\tpassage_uid VARCHAR(32) NOT NULL, \n\trun_id UUID NOT NULL, \n\tversion_id UUID NOT NULL, \n\tdocument_id UUID NOT NULL, \n\tsource_id UUID NOT NULL, \n\tinstitution_id UUID, \n\tseq INTEGER NOT NULL, \n\tparent_id UUID, \n\tpart_index INTEGER, \n\tkind VARCHAR(24) NOT NULL, \n\tclause_ref VARCHAR(64), \n\theading TEXT, \n\tsection_path TEXT[] DEFAULT '{}' NOT NULL, \n\tcontext TEXT DEFAULT '' NOT NULL, \n\tpassage_text TEXT NOT NULL, \n\ttext_sha256 VARCHAR(64) NOT NULL, \n\tsegments JSONB NOT NULL, \n\tpdf_page_start INTEGER, \n\tpdf_page_end INTEGER, \n\tprinted_page_start VARCHAR(16), \n\tprinted_page_end VARCHAR(16), \n\tdocx_location TEXT, \n\ttoken_count INTEGER NOT NULL, \n\tembed BOOLEAN NOT NULL, \n\treference_markers TEXT[] DEFAULT '{}' NOT NULL, \n\tneeds_manual_verification BOOLEAN NOT NULL, \n\tverification_reasons TEXT[] DEFAULT '{}' NOT NULL, \n\tchunker_version VARCHAR(32) NOT NULL, \n\ttokenizer_version VARCHAR(32) NOT NULL, \n\tbm25_tf JSONB NOT NULL, \n\tbm25_len INTEGER NOT NULL, \n\tCONSTRAINT pk_kb_passages PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_passages_passage_uid UNIQUE (passage_uid), \n\tCONSTRAINT fk_kb_passages_run_id_kb_extraction_runs FOREIGN KEY(run_id) REFERENCES kb_extraction_runs (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_passages_version_id_kb_document_versions FOREIGN KEY(version_id) REFERENCES kb_document_versions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_passages_document_id_kb_documents FOREIGN KEY(document_id) REFERENCES kb_documents (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_passages_source_id_kb_sources FOREIGN KEY(source_id) REFERENCES kb_sources (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_passages_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_passages_parent_id_kb_passages FOREIGN KEY(parent_id) REFERENCES kb_passages (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_passages_clause_ref ON kb_passages (clause_ref)',
    'CREATE INDEX ix_kb_passages_document_id ON kb_passages (document_id)',
    'CREATE INDEX ix_kb_passages_institution_id ON kb_passages (institution_id)',
    'CREATE INDEX ix_kb_passages_run_id ON kb_passages (run_id)',
    'CREATE INDEX ix_kb_passages_source_id ON kb_passages (source_id)',
    'CREATE INDEX ix_kb_passages_version_id ON kb_passages (version_id)',
    "CREATE TABLE kb_units (\n\tid BIGSERIAL NOT NULL, \n\trun_id UUID NOT NULL, \n\tinstitution_id UUID, \n\tseq INTEGER NOT NULL, \n\tunit_type VARCHAR(24) NOT NULL, \n\tpdf_page INTEGER, \n\tprinted_page VARCHAR(16), \n\tprinted_page_method VARCHAR(64), \n\tdocx_block INTEGER, \n\ttable_index INTEGER, \n\ttable_row INTEGER, \n\ttable_col INTEGER, \n\tstyle VARCHAR(64), \n\traw_text TEXT NOT NULL, \n\traw_sha256 VARCHAR(64) NOT NULL, \n\tnorm_text TEXT NOT NULL, \n\tquality VARCHAR(16) NOT NULL, \n\tflags JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tCONSTRAINT pk_kb_units PRIMARY KEY (id), \n\tCONSTRAINT uq_kb_units_run_id_seq UNIQUE (run_id, seq), \n\tCONSTRAINT fk_kb_units_run_id_kb_extraction_runs FOREIGN KEY(run_id) REFERENCES kb_extraction_runs (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_units_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_units_institution_id ON kb_units (institution_id)',
    'CREATE INDEX ix_kb_units_run_id ON kb_units (run_id)',
    'CREATE TABLE kb_embeddings (\n\tpassage_id UUID NOT NULL, \n\tconfig_id UUID NOT NULL, \n\tinstitution_id UUID, \n\tinput_sha256 VARCHAR(64) NOT NULL, \n\tembedding VECTOR(384) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_embeddings PRIMARY KEY (passage_id, config_id), \n\tCONSTRAINT fk_kb_embeddings_passage_id_kb_passages FOREIGN KEY(passage_id) REFERENCES kb_passages (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_embeddings_config_id_kb_embedding_configs FOREIGN KEY(config_id) REFERENCES kb_embedding_configs (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_embeddings_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES institutions (id) ON DELETE RESTRICT\n)',
    'CREATE INDEX ix_kb_embeddings_institution_id ON kb_embeddings (institution_id)',
    "CREATE TABLE kb_requirement_links (\n\tid UUID DEFAULT gen_random_uuid() NOT NULL, \n\trequirement_id UUID NOT NULL, \n\tversion_id UUID, \n\tpassage_id UUID, \n\tstatus VARCHAR(24) NOT NULL, \n\tlinker_version VARCHAR(32) NOT NULL, \n\tdetail JSONB DEFAULT '{}'::jsonb NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_kb_requirement_links PRIMARY KEY (id), \n\tCONSTRAINT ck_kb_requirement_links_status CHECK (status IN ('clause_located','page_only','not_located','source_not_ingested','no_location')), \n\tCONSTRAINT uq_kb_requirement_links_requirement_id_linker_version UNIQUE (requirement_id, linker_version), \n\tCONSTRAINT fk_kb_requirement_links_requirement_id_kb_requirements FOREIGN KEY(requirement_id) REFERENCES kb_requirements (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_requirement_links_version_id_kb_document_versions FOREIGN KEY(version_id) REFERENCES kb_document_versions (id) ON DELETE RESTRICT, \n\tCONSTRAINT fk_kb_requirement_links_passage_id_kb_passages FOREIGN KEY(passage_id) REFERENCES kb_passages (id) ON DELETE RESTRICT\n)",
    'CREATE INDEX ix_kb_requirement_links_passage_id ON kb_requirement_links (passage_id)',
    'CREATE INDEX ix_kb_requirement_links_requirement_id ON kb_requirement_links (requirement_id)',
]

TENANT_TABLES = [
    "kb_sources", "kb_source_status_events", "kb_documents", "kb_document_versions", "kb_extraction_runs",
    "kb_units", "kb_passages", "kb_embeddings", "kb_ingest_jobs",
]
GLOBAL_TABLES = [
    "kb_embedding_configs", "kb_imports", "kb_requirements", "kb_requirement_links",
    "kb_functional_requirements", "kb_delta_records",
]
IMMUTABLE = [
    "kb_source_status_events", "kb_units", "kb_passages", "kb_embeddings", "kb_embedding_configs", "kb_imports",
    "kb_requirements", "kb_requirement_links", "kb_functional_requirements", "kb_delta_records",
]
# kb_sources / kb_documents: the runtime role has no UPDATE grant (registry corrections are an
# operator action); status changes are recorded as new kb_source_status_events rows.

FUNCTIONS = """
CREATE OR REPLACE FUNCTION app_kb_write_mode() RETURNS text LANGUAGE sql STABLE AS $$
  SELECT coalesce(nullif(current_setting('ethiclens.kb_write', true), ''), '')
$$;
CREATE OR REPLACE FUNCTION kb_claim_job(p_worker text, p_lease_s integer)
RETURNS TABLE(job_id uuid, job_institution_id uuid, job_version_id uuid, job_kind text, job_attempts integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  -- Exhausted jobs whose lease expired are failed, never retried silently.
  UPDATE kb_ingest_jobs SET status = 'failed', error_code = 'lease_expired_max_attempts',
         error_message = 'Worker lease expired after the maximum number of attempts', finished_at = now(),
         updated_at = now(), lease_owner = NULL
   WHERE status = 'running' AND lease_expires_at < now() AND attempts >= max_attempts;
  RETURN QUERY
  UPDATE kb_ingest_jobs j
     SET status = 'running', lease_owner = left(p_worker, 64),
         lease_expires_at = now() + make_interval(secs => p_lease_s), attempts = j.attempts + 1, updated_at = now()
   WHERE j.id = (SELECT q.id FROM kb_ingest_jobs q
                  WHERE (q.status = 'queued' OR (q.status = 'running' AND q.lease_expires_at < now()))
                    AND q.attempts < q.max_attempts
                  ORDER BY q.created_at, q.id FOR UPDATE SKIP LOCKED LIMIT 1)
  RETURNING j.id, j.institution_id, j.version_id, j.kind::text, j.attempts;
END $$;
CREATE OR REPLACE FUNCTION kb_version_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (to_jsonb(NEW) - 'lifecycle_status') IS DISTINCT FROM (to_jsonb(OLD) - 'lifecycle_status') THEN
    RAISE EXCEPTION 'kb_document_versions content is immutable' USING ERRCODE = 'check_violation';
  END IF;
  IF NOT (OLD.lifecycle_status IN ('current','unverified','draft') AND NEW.lifecycle_status IN ('superseded','historical'))
     AND NEW.lifecycle_status IS DISTINCT FROM OLD.lifecycle_status THEN
    RAISE EXCEPTION 'invalid lifecycle transition % -> %', OLD.lifecycle_status, NEW.lifecycle_status
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION kb_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'running' THEN
    RAISE EXCEPTION 'finished extraction runs are immutable' USING ERRCODE = 'check_violation';
  END IF;
  IF (to_jsonb(NEW) - ARRAY['status','coverage','document_info','raw_sha256','error_code','finished_at'])
     IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','coverage','document_info','raw_sha256','error_code','finished_at']) THEN
    RAISE EXCEPTION 'extraction run identity is immutable' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
"""


def _policies(table: str, tenant: bool) -> list[str]:
    if tenant:
        read = (
            "(institution_id IS NULL AND (app_user_id() IS NOT NULL OR app_kb_write_mode() = 'global')) "
            "OR institution_id = ANY(app_tenant_ids())"
        )
        write = (
            "(institution_id IS NULL AND app_kb_write_mode() = 'global') "
            "OR (institution_id = ANY(app_tenant_ids()) AND app_kb_write_mode() = 'tenant')"
        )
    else:
        read = "app_user_id() IS NOT NULL OR app_kb_write_mode() <> ''"
        write = "app_kb_write_mode() = 'global'"
    return [
        f"CREATE POLICY p_select ON {table} FOR SELECT USING ({read})",
        f"CREATE POLICY p_insert ON {table} FOR INSERT WITH CHECK ({write})",
        f"CREATE POLICY p_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})",
    ]


PERMISSIONS = [
    ("kb.source.read", "global", "Read globally available official sources, passages and search (no appointment needed)"),
    ("kb.requirement.read", "global", "Read the imported provisional requirement baseline (internal development reference)"),
    ("kb.institution.read", "global", "Read institution-specific knowledge content of institutions where the role is held"),
    ("kb.global.manage", "platform", "Register, version and ingest globally available official sources"),
    ("kb.institution.manage", "institution", "Register, version and ingest institution-specific sources (SOPs, policies)"),
]
ROLES = [
    ("knowledge_steward", "Knowledge steward", "knowledge_management", "institution", "institution_admin", True, False, True,
     "Proposed software role (SA-4b Stakeholders 'Knowledge steward (software)', not an ICMR role): maintains the "
     "institution's knowledge sources. No study content, review, vote or rule-activation rights."),
    ("platform_knowledge_steward", "Platform knowledge steward", "knowledge_management", "platform", "platform_admin", True,
     False, True,
     "Engineering role: maintains the platform's official-source corpus. Granted only by the operator CLI. No study "
     "content, review, vote or rule-activation rights."),
]
ALL_ROLES = [
    "platform_admin", "institution_admin", "head_of_institution", "institution_auditor", "ec_secretariat_staff",
    "finance_officer", "researcher", "external_expert", "ec_chair", "ec_vice_chair", "ec_member_secretary",
    "ec_alternate_member_secretary", "ec_member", "ec_alternate_member", "ec_special_invitee",
    "knowledge_steward", "platform_knowledge_steward",
]
REQUIREMENT_READERS = [
    "institution_admin", "head_of_institution", "institution_auditor", "ec_secretariat_staff", "ec_chair",
    "ec_vice_chair", "ec_member_secretary", "ec_alternate_member_secretary", "ec_member", "ec_alternate_member",
    "knowledge_steward", "platform_knowledge_steward",
]
INSTITUTION_READERS = [
    "institution_admin", "head_of_institution", "institution_auditor", "ec_secretariat_staff", "ec_chair",
    "ec_vice_chair", "ec_member_secretary", "ec_alternate_member_secretary", "ec_member", "ec_alternate_member",
    "ec_special_invitee", "knowledge_steward",
]
ROLE_PERMISSIONS = (
    [(r, "kb.source.read") for r in ALL_ROLES]
    + [(r, "kb.requirement.read") for r in REQUIREMENT_READERS]
    + [(r, "kb.institution.read") for r in INSTITUTION_READERS]
    + [("platform_knowledge_steward", "kb.global.manage"), ("knowledge_steward", "kb.institution.manage")]
)


def _q(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return "'" + str(v).replace("'", "''") + "'"


def upgrade() -> None:
    for stmt in DDL:
        op.execute(stmt)
    op.execute(FUNCTIONS)
    op.execute(f"REVOKE ALL ON FUNCTION app_kb_write_mode() FROM PUBLIC; GRANT EXECUTE ON FUNCTION app_kb_write_mode() TO {APP}")
    op.execute(
        f"REVOKE ALL ON FUNCTION kb_claim_job(text, integer) FROM PUBLIC; "
        f"GRANT EXECUTE ON FUNCTION kb_claim_job(text, integer) TO {APP}"
    )
    all_kb = TENANT_TABLES + GLOBAL_TABLES
    op.execute(f"REVOKE ALL ON {', '.join(all_kb)} FROM PUBLIC")
    op.execute(f"GRANT SELECT ON {', '.join(all_kb)} TO {APP}")
    op.execute(
        f"GRANT INSERT ON kb_sources, kb_source_status_events, kb_documents, kb_document_versions, kb_extraction_runs, "
        f"kb_units, kb_passages, kb_embeddings, kb_embedding_configs, kb_ingest_jobs, kb_requirement_links TO {APP}"
    )
    op.execute(f"GRANT UPDATE ON kb_document_versions, kb_extraction_runs, kb_ingest_jobs TO {APP}")
    op.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {APP}")
    for t in IMMUTABLE:
        op.execute(
            f"CREATE TRIGGER trg_{t}_no_mutation BEFORE UPDATE OR DELETE OR TRUNCATE ON {t} "
            "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
        )
    for t in ("kb_document_versions", "kb_extraction_runs", "kb_ingest_jobs"):
        op.execute(f"CREATE TRIGGER trg_{t}_no_delete BEFORE DELETE OR TRUNCATE ON {t} FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()")
    op.execute("CREATE TRIGGER trg_kb_version_guard BEFORE UPDATE ON kb_document_versions FOR EACH ROW EXECUTE FUNCTION kb_version_guard()")
    op.execute("CREATE TRIGGER trg_kb_run_guard BEFORE UPDATE ON kb_extraction_runs FOR EACH ROW EXECUTE FUNCTION kb_run_guard()")
    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        for s in _policies(t, True):
            op.execute(s)
    for t in GLOBAL_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        for s in _policies(t, False):
            op.execute(s)

    op.execute("ALTER TABLE permissions DROP CONSTRAINT ck_permissions_scope")
    op.execute(
        "ALTER TABLE permissions ADD CONSTRAINT ck_permissions_scope "
        "CHECK (scope_type IN ('platform','institution','committee','study','global'))"
    )
    for key, scope, desc in PERMISSIONS:
        op.execute(f"INSERT INTO permissions (key, scope_type, confidential, description) VALUES ({_q(key)}, {_q(scope)}, false, {_q(desc)})")
    for r in ROLES:
        op.execute(
            "INSERT INTO roles (key, name, category, scope_type, granted_via, requires_mfa, requires_appointment, is_staff, description) "
            f"VALUES ({', '.join(_q(v) for v in r)})"
        )
    for role, perm in ROLE_PERMISSIONS:
        op.execute(f"INSERT INTO role_permissions (role_key, permission_key) VALUES ({_q(role)}, {_q(perm)})")


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_key LIKE 'kb.%' "
        "OR role_key IN ('knowledge_steward','platform_knowledge_steward')"
    )
    op.execute("DELETE FROM roles WHERE key IN ('knowledge_steward','platform_knowledge_steward')")
    op.execute("DELETE FROM permissions WHERE key LIKE 'kb.%'")
    op.execute("ALTER TABLE permissions DROP CONSTRAINT ck_permissions_scope")
    op.execute(
        "ALTER TABLE permissions ADD CONSTRAINT ck_permissions_scope "
        "CHECK (scope_type IN ('platform','institution','committee','study'))"
    )
    order = [
        "kb_requirement_links", "kb_delta_records", "kb_functional_requirements", "kb_requirements", "kb_imports",
        "kb_ingest_jobs", "kb_embeddings", "kb_embedding_configs", "kb_passages", "kb_units", "kb_extraction_runs",
        "kb_document_versions", "kb_documents", "kb_source_status_events", "kb_sources",
    ]
    for t in order:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS kb_claim_job(text, integer)")
    op.execute("DROP FUNCTION IF EXISTS kb_run_guard(); DROP FUNCTION IF EXISTS kb_version_guard(); DROP FUNCTION IF EXISTS app_kb_write_mode()")
