"""Knowledge-base entities (F3).

Baseline data-model entities (SA-4b D_Data_Model): SourceDocument (M15/M20; "Permanent"),
Requirement (RTM row; "Versioned"), EvidenceQuote (M05; F3 provides the verification
infrastructure, findings are F5). Engineering entities: document/version/extraction/unit/
passage/embedding/job/import tables that make provenance verifiable.

Visibility: ``institution_id IS NULL`` = globally available official content; otherwise the row
belongs to one institution and is isolated by RLS (migration 0006). Source content, extraction,
passages and embeddings are immutable once written (triggers); history is never overwritten.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk

EMBEDDING_DIMENSIONS = 384

SOURCE_STATUSES = (  # FR-SRC-01 / Source_Status_Taxonomy (SA-4b), verbatim
    "Not accessed",
    "Inaccessible",
    "Located only (not retrieved/read)",
    "Accessed — extraction pending",
    "Partially extracted",
    "Extracted — applicability unresolved",
    "Extracted — interpretation awaiting expert review",
    "Rule awaiting implementation and testing",
    "Rule authorised for activation",
    "Draft / non-operative (recorded only)",
    "Historical / superseded (recorded only)",
    "Duplicate record",
)
AUTHORITY_CLASSES = (
    "statutory",  # Acts, Rules, Gazette notifications (binding law)
    "regulatory",  # regulator guidance / orders / notices
    "national_guideline",  # ICMR/DBT national ethical guidelines
    "advisory",  # FAQs, advisories, guidance notes, policy statements
    "form_or_template",  # forms, sample formats
    "judicial",
    "institutional",  # institution SOPs / policies
    "unclassified",
)


def _uid(*fk, nullable: bool = False, index: bool = False) -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), *fk, nullable=nullable, index=index)


def _inst() -> Mapped[uuid.UUID | None]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=True, index=True
    )


class KbSource(Base):
    """Canonical source-document registry entry (SourceDocument). ``register_id`` is the
    Source_Register ID (SRC-nnn) when one exists; core documents the RTM cites by title carry a
    clearly local ``source_key``."""

    __tablename__ = "kb_sources"
    __table_args__ = (
        CheckConstraint(f"authority_class IN {AUTHORITY_CLASSES!r}", name="authority_class"),
        CheckConstraint("activation_status = 'not_authorised'", name="no_activation_in_f3"),
        CheckConstraint("origin IN ('source_register','core_local','acquired_local','institution')", name="origin"),
        CheckConstraint(f"baseline_status IS NULL OR baseline_status IN {SOURCE_STATUSES!r}", name="baseline_status"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    source_key: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    register_id: Mapped[str | None] = mapped_column(String(16), unique=True)
    parent_id: Mapped[uuid.UUID | None] = _uid(ForeignKey("kb_sources.id", ondelete="RESTRICT"), nullable=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    origin: Mapped[str] = mapped_column(String(24), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    issuing_authority: Mapped[str | None] = mapped_column(Text)
    official_url: Mapped[str | None] = mapped_column(Text)
    publication_info: Mapped[str | None] = mapped_column(Text)
    effective_info: Mapped[str | None] = mapped_column(Text)  # verbatim; never parsed into a date
    jurisdiction: Mapped[str | None] = mapped_column(Text)
    version_history: Mapped[str | None] = mapped_column(Text)
    authority_class: Mapped[str] = mapped_column(String(24), nullable=False)
    authority_text: Mapped[str | None] = mapped_column(Text)  # Source_Register "Legal / advisory status"
    ext_group: Mapped[str | None] = mapped_column(String(32))
    applicable_categories: Mapped[str | None] = mapped_column(Text)
    applicability_conditions: Mapped[str | None] = mapped_column(Text)
    superseded_provisions: Mapped[str | None] = mapped_column(Text)
    related_requirement_ids: Mapped[str | None] = mapped_column(Text)
    outstanding_questions: Mapped[str | None] = mapped_column(Text)
    baseline_status: Mapped[str | None] = mapped_column(String(64))  # Source_Status_Current (authoritative baseline)
    baseline_status_detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    activation_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="not_authorised")
    notes: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()


class KbSourceStatusEvent(Base):
    """Append-only status history (FR-SRC-01): baseline history rows, the baseline current row,
    proposed delta updates and F3 ingestion results - each labelled by origin."""

    __tablename__ = "kb_source_status_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_sources.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    origin: Mapped[str] = mapped_column(String(64), nullable=False)
    batch: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    access_result: Mapped[str | None] = mapped_column(Text)
    audit_status: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    recorded_at: Mapped[datetime] = created_at()


class KbDocument(Base):
    """One physical document (e.g. one form in one format) under a registry source."""

    __tablename__ = "kb_documents"
    __table_args__ = (
        CheckConstraint(
            "acquisition_status IN ('acquired','not_acquired','inaccessible','metadata_only')", name="acquisition"
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_sources.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    document_key: Mapped[str] = mapped_column(String(96), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    form_key: Mapped[str | None] = mapped_column(String(16))
    representation: Mapped[str | None] = mapped_column(String(8))
    historical_ref: Mapped[str | None] = mapped_column(Text)
    official_url: Mapped[str | None] = mapped_column(Text)
    acquisition_status: Mapped[str] = mapped_column(String(16), nullable=False)
    acquisition_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class KbDocumentVersion(Base):
    """Immutable bytes of one document version (content-addressed by SHA-256)."""

    __tablename__ = "kb_document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "sha256"),
        CheckConstraint(
            "lifecycle_status IN ('current','superseded','draft','unverified','historical')", name="lifecycle"
        ),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),
        CheckConstraint(
            "media_type IN ('application/pdf',"
            "'application/vnd.openxmlformats-officedocument.wordprocessingml.document')",
            name="media_type",
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    document_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_documents.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    version_label: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    media_type: Mapped[str] = mapped_column(String(96), nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieval_url: Mapped[str | None] = mapped_column(Text)
    retrieval_method: Mapped[str | None] = mapped_column(Text)
    acquisition_record: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    publication_info: Mapped[str | None] = mapped_column(Text)
    effective_info: Mapped[str | None] = mapped_column(Text)
    lifecycle_status: Mapped[str] = mapped_column(String(16), nullable=False)
    supersedes_version_id: Mapped[uuid.UUID | None] = _uid(
        ForeignKey("kb_document_versions.id", ondelete="RESTRICT"), nullable=True
    )
    historical_sha256: Mapped[str | None] = mapped_column(String(64))
    historical_sha256_match: Mapped[bool | None] = mapped_column(Boolean)
    registered_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    registered_at: Mapped[datetime] = created_at()


class KbExtractionRun(Base):
    __tablename__ = "kb_extraction_runs"
    __table_args__ = (
        CheckConstraint("status IN ('running','succeeded','failed')", name="status"),
        Index(
            "uq_kb_extraction_runs_succeeded",
            "version_id",
            "pipeline_key",
            unique=True,
            postgresql_where=text("status = 'succeeded'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    version_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_document_versions.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    pipeline_key: Mapped[str] = mapped_column(String(64), nullable=False)  # hash of extractor+chunker+params
    extractor: Mapped[str] = mapped_column(String(64), nullable=False)
    extractor_version: Mapped[str] = mapped_column(String(32), nullable=False)
    chunker_version: Mapped[str] = mapped_column(String(32), nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    coverage: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    document_info: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    raw_sha256: Mapped[str | None] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(48))
    started_at: Mapped[datetime] = created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbUnit(Base):
    """One extraction unit: a PDF page, or a DOCX paragraph / table cell / note / header-footer."""

    __tablename__ = "kb_units"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_extraction_runs.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_type: Mapped[str] = mapped_column(String(24), nullable=False)
    pdf_page: Mapped[int | None] = mapped_column(Integer)
    printed_page: Mapped[str | None] = mapped_column(String(16))
    printed_page_method: Mapped[str | None] = mapped_column(String(64))
    docx_block: Mapped[int | None] = mapped_column(Integer)
    table_index: Mapped[int | None] = mapped_column(Integer)
    table_row: Mapped[int | None] = mapped_column(Integer)
    table_col: Mapped[int | None] = mapped_column(Integer)
    style: Mapped[str | None] = mapped_column(String(64))
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    raw_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    norm_text: Mapped[str] = mapped_column(Text, nullable=False)
    quality: Mapped[str] = mapped_column(String(16), nullable=False)
    flags: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class KbPassage(Base):
    __tablename__ = "kb_passages"
    id: Mapped[uuid.UUID] = uuid_pk()
    passage_uid: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    run_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_extraction_runs.id", ondelete="RESTRICT"), index=True)
    version_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_document_versions.id", ondelete="RESTRICT"), index=True)
    document_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_documents.id", ondelete="RESTRICT"), index=True)
    source_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_sources.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = _inst()
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = _uid(ForeignKey("kb_passages.id", ondelete="RESTRICT"), nullable=True)
    part_index: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    clause_ref: Mapped[str | None] = mapped_column(String(64), index=True)
    heading: Mapped[str | None] = mapped_column(Text)
    section_path: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'"))
    context: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    passage_text: Mapped[str] = mapped_column(Text, nullable=False)
    text_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    segments: Mapped[list] = mapped_column(JSONB, nullable=False)
    pdf_page_start: Mapped[int | None] = mapped_column(Integer)
    pdf_page_end: Mapped[int | None] = mapped_column(Integer)
    printed_page_start: Mapped[str | None] = mapped_column(String(16))
    printed_page_end: Mapped[str | None] = mapped_column(String(16))
    docx_location: Mapped[str | None] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    embed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reference_markers: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'"))
    needs_manual_verification: Mapped[bool] = mapped_column(Boolean, nullable=False)
    verification_reasons: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'"))
    chunker_version: Mapped[str] = mapped_column(String(32), nullable=False)
    tokenizer_version: Mapped[str] = mapped_column(String(32), nullable=False)
    bm25_tf: Mapped[dict] = mapped_column(JSONB, nullable=False)
    bm25_len: Mapped[int] = mapped_column(Integer, nullable=False)


class KbEmbeddingConfig(Base):
    __tablename__ = "kb_embedding_configs"
    id: Mapped[uuid.UUID] = uuid_pk()
    config_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_repo: Mapped[str] = mapped_column(String(128), nullable=False)
    revision: Mapped[str] = mapped_column(String(64), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    normalize: Mapped[bool] = mapped_column(Boolean, nullable=False)
    pooling: Mapped[str] = mapped_column(String(16), nullable=False)
    max_seq_length: Mapped[int] = mapped_column(Integer, nullable=False)
    query_instruction: Mapped[str] = mapped_column(Text, nullable=False)
    weights_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = created_at()


class KbEmbedding(Base):
    __tablename__ = "kb_embeddings"
    passage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kb_passages.id", ondelete="RESTRICT"), primary_key=True
    )
    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kb_embedding_configs.id", ondelete="RESTRICT"), primary_key=True
    )
    institution_id: Mapped[uuid.UUID | None] = _inst()
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=False)
    created_at: Mapped[datetime] = created_at()


class KbIngestJob(Base):
    """Persistent, resumable job record. A job is leased by one worker at a time; a stale lease
    (crashed worker) is reclaimable; every stage is idempotent."""

    __tablename__ = "kb_ingest_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','succeeded','failed','cancelled')", name="status"),
        CheckConstraint("kind IN ('extract_index','embed')", name="kind"),
        Index(
            "uq_kb_ingest_jobs_active",
            "version_id",
            "kind",
            unique=True,
            postgresql_where=text("status IN ('queued','running')"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID | None] = _inst()
    version_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_document_versions.id", ondelete="RESTRICT"), index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    stage: Mapped[str | None] = mapped_column(String(32))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    error_code: Mapped[str | None] = mapped_column(String(48))
    error_message: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbImport(Base):
    """One deterministic import of a baseline dataset (workbook sheet or CSV)."""

    __tablename__ = "kb_imports"
    __table_args__ = (UniqueConstraint("dataset", "source_sha256", "importer_version"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    source_file: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    sheet: Mapped[str | None] = mapped_column(String(64))
    importer_version: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    imported_at: Mapped[datetime] = created_at()


class KbRequirement(Base):
    """One RTM row, imported verbatim (``raw``) with typed copies of the key columns. Parent,
    atomic-child, superseded and obligation-type distinctions come from the row's own Status
    text; nothing is promoted to an enforceable rule."""

    __tablename__ = "kb_requirements"
    __table_args__ = (
        UniqueConstraint("import_id", "req_id"),
        CheckConstraint("record_kind IN ('parent','atomic_child','requirement','superseded')", name="record_kind"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    import_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_imports.id", ondelete="RESTRICT"), index=True)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    req_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status_text: Mapped[str] = mapped_column(Text, nullable=False)
    record_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    obligation_type: Mapped[str] = mapped_column(String(48), nullable=False)
    parent_req_id: Mapped[str | None] = mapped_column(String(32), index=True)
    superseded_by_text: Mapped[str | None] = mapped_column(Text)
    source_document_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[uuid.UUID | None] = _uid(
        ForeignKey("kb_sources.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    source_resolution: Mapped[str] = mapped_column(String(24), nullable=False)
    clause_ref: Mapped[str | None] = mapped_column(Text)
    printed_page: Mapped[str | None] = mapped_column(Text)
    pdf_page: Mapped[str | None] = mapped_column(Text)
    statement: Mapped[str] = mapped_column(Text, nullable=False)  # paraphrase from the baseline (not source text)
    modal_verb: Mapped[str | None] = mapped_column(Text)
    classification: Mapped[str | None] = mapped_column(Text)
    normative_strength: Mapped[str | None] = mapped_column(Text)
    applicability: Mapped[str | None] = mapped_column(Text)
    exceptions: Mapped[str | None] = mapped_column(Text)
    responsible: Mapped[str | None] = mapped_column(Text)
    authorising_authority: Mapped[str | None] = mapped_column(Text)
    legal_authority: Mapped[str | None] = mapped_column(Text)
    external_dependency: Mapped[str | None] = mapped_column(Text)
    enforcement_level: Mapped[str | None] = mapped_column(Text)
    open_questions: Mapped[str | None] = mapped_column(Text)
    related_ids: Mapped[str | None] = mapped_column(Text)
    added_in: Mapped[str | None] = mapped_column(Text)
    state_extraction: Mapped[str | None] = mapped_column(Text)
    state_interpretation: Mapped[str | None] = mapped_column(Text)
    state_expert_validation: Mapped[str | None] = mapped_column(Text)
    state_implementation: Mapped[str | None] = mapped_column(Text)
    state_testing: Mapped[str | None] = mapped_column(Text)
    state_activation: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False)


class KbRequirementLink(Base):
    """Association of a requirement's stated location with ingested source text.

    clause_located      the stated clause marker was found on the stated PDF page and the passage
                        holding it is linked (location only - the baseline statement is a
                        paraphrase, so its wording is NOT verified against the source)
    page_only           the stated page exists with text, but the clause marker was not found
    not_located         the stated page does not exist or has no extractable text (e.g. scanned)
    source_not_ingested the requirement's source has no ingested version
    no_location         the baseline row gives no usable PDF page"""

    __tablename__ = "kb_requirement_links"
    __table_args__ = (
        CheckConstraint(
            "status IN ('clause_located','page_only','not_located','source_not_ingested','no_location')",
            name="status",
        ),
        UniqueConstraint("requirement_id", "linker_version"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    requirement_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_requirements.id", ondelete="RESTRICT"), index=True)
    version_id: Mapped[uuid.UUID | None] = _uid(
        ForeignKey("kb_document_versions.id", ondelete="RESTRICT"), nullable=True
    )
    passage_id: Mapped[uuid.UUID | None] = _uid(
        ForeignKey("kb_passages.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    linker_version: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()


class KbFunctionalRequirement(Base):
    """Proposed implementation requirement (Functional_Reqs + FR_Disposition + allocation)."""

    __tablename__ = "kb_functional_requirements"
    __table_args__ = (UniqueConstraint("import_id", "fr_id"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    import_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_imports.id", ondelete="RESTRICT"), index=True)
    fr_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    area: Mapped[str | None] = mapped_column(Text)
    requirement: Mapped[str] = mapped_column(Text, nullable=False)
    basis: Mapped[str | None] = mapped_column(Text)
    basis_type: Mapped[str | None] = mapped_column(Text)
    acceptance: Mapped[str | None] = mapped_column(Text)
    status_latest: Mapped[str | None] = mapped_column(Text)
    disposition: Mapped[str | None] = mapped_column(Text)
    implementation_status: Mapped[str | None] = mapped_column(Text)
    allocation: Mapped[str | None] = mapped_column(Text)
    external_dependencies: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False)


class KbDeltaRecord(Base):
    """Provisional source-audit delta / blocker records, reconciled against the RTM import."""

    __tablename__ = "kb_delta_records"
    __table_args__ = (
        UniqueConstraint("import_id", "record_id", "operation"),
        CheckConstraint(
            "reconciliation IN ('new_provisional','source_update_proposed','blocker_open','already_in_baseline')",
            name="reconciliation",
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    import_id: Mapped[uuid.UUID] = _uid(ForeignKey("kb_imports.id", ondelete="RESTRICT"), index=True)
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    record_id: Mapped[str] = mapped_column(String(48), nullable=False)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[uuid.UUID | None] = _uid(ForeignKey("kb_sources.id", ondelete="RESTRICT"), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text)
    existing_refs: Mapped[str | None] = mapped_column(Text)
    existing_refs_resolved: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    verification_status: Mapped[str | None] = mapped_column(Text)
    reconciliation: Mapped[str] = mapped_column(String(32), nullable=False)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False)
