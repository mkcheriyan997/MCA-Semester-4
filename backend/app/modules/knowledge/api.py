"""Knowledge-base API (F3): source registry, versions, passages, search, requirement baseline,
evidence verification, original downloads, ingestion jobs and institution document registration.

Access control (deny by default, audited denials through ``authorize``/``deny``):
* ``kb.source.read`` (scope global) - globally available official content.
* ``kb.institution.read`` - institution-specific content, only for institutions in which the
  caller holds a grant carrying it (``policy.institutions_permitting``); other institutions'
  content is filtered BEFORE ranking and answers 404 on direct access. RLS (0006) enforces the
  membership boundary underneath.
* ``kb.requirement.read`` - the imported provisional requirement baseline.
* ``kb.global.manage`` (platform) / ``kb.institution.manage`` (institution) - management; the
  RLS write mode ``ethiclens.kb_write`` is set only after that check, and every management action
  is recorded in the governance audit trail.

Everything returned is source text, provenance or ranking signal - never an interpretation, an
applicability decision, a compliance claim or an active rule.
"""

from __future__ import annotations

import dataclasses
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingProvider, EmbeddingUnavailable, get_embedding_provider
from app.api.deps import Principal, authorize, check, client_meta, clock_of, deny, require_principal, settings_of
from app.core.errors import AppError
from app.db.session import get_db, set_tenant_context
from app.engines.authz import policy
from app.modules.audit import service as audit
from app.modules.governance.models import Institution
from app.modules.knowledge import evidence, ingest
from app.modules.knowledge import search as kbsearch
from app.modules.knowledge.extract.filetypes import UnsupportedFile, detect
from app.modules.knowledge.models import (
    AUTHORITY_CLASSES,
    KbDeltaRecord,
    KbDocument,
    KbDocumentVersion,
    KbExtractionRun,
    KbImport,
    KbIngestJob,
    KbPassage,
    KbRequirement,
    KbRequirementLink,
    KbSource,
    KbSourceStatusEvent,
)
from app.modules.knowledge.store import ChecksumMismatch, OriginalStore

router = APIRouter(prefix="/kb", tags=["knowledge"])
NOT_FOUND = "Not found."
PROVISIONAL_NOTE = (
    "Provisional development baseline imported from SA-4b. Not legal advice, not an active rule, "
    "not a compliance determination; interpretation awaits qualified review."
)


# --- helpers ---------------------------------------------------------------------------------------
def _nf() -> AppError:
    return AppError(NOT_FOUND, code="not_found", status_code=404)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _readable_institutions(request: Request, p: Principal, permission: str = "kb.institution.read") -> frozenset:
    c = p.catalog
    return policy.institutions_permitting(
        p.subject,
        permission,
        now=clock_of(request).now(),
        role_permissions=c.role_permissions,
        role_requires_mfa=c.role_requires_mfa,
    )


def _scope(request: Request, p: Principal) -> kbsearch.Scope:
    authorize(request, p, "kb.source.read", object_type="kb_source")
    return kbsearch.Scope(global_content=True, institutions=_readable_institutions(request, p))


def _visible_inst(scope: kbsearch.Scope, institution_id) -> bool:
    return institution_id is None or institution_id in scope.institutions


def _get_visible(db: Session, model, obj_id, scope: kbsearch.Scope):
    obj = db.get(model, obj_id)  # RLS first; then the permission-level institution filter
    if obj is None or not _visible_inst(scope, obj.institution_id):
        raise _nf()
    return obj


def _audit(request: Request, db: Session, p: Principal, **kw) -> None:
    audit.governance(db, actor=p.actor(), correlation_id=client_meta(request).correlation_id, **kw)


def _store(request: Request) -> OriginalStore:
    return OriginalStore(settings_of(request).kb_store_dir)


def _provider(request: Request) -> EmbeddingProvider | None:
    """Embedding provider, or None when unavailable (keyword search keeps working)."""
    factory = getattr(request.app.state, "embedding_provider_factory", None)
    try:
        return factory() if factory is not None else get_embedding_provider(settings_of(request))
    except EmbeddingUnavailable:
        return None


def _write_mode(db: Session, p: Principal, mode: str) -> None:
    """Enable RLS knowledge-base writes for this transaction - only ever after authorisation."""
    set_tenant_context(db, dataclasses.replace(p.ctx, kb_write=mode))


def _latest_run(db: Session, version_id) -> KbExtractionRun | None:
    return (
        db.execute(
            select(KbExtractionRun)
            .where(KbExtractionRun.version_id == version_id, KbExtractionRun.status == "succeeded")
            .order_by(KbExtractionRun.finished_at.desc())
        )
        .scalars()
        .first()
    )


def _latest_import(db: Session, dataset: str) -> KbImport | None:
    return (
        db.execute(select(KbImport).where(KbImport.dataset == dataset).order_by(KbImport.imported_at.desc()))
        .scalars()
        .first()
    )


# --- views -----------------------------------------------------------------------------------------
def _source_brief(s: KbSource) -> dict:
    return {
        "id": str(s.id),
        "source_key": s.source_key,
        "register_id": s.register_id,
        "title": s.title,
        "issuing_authority": s.issuing_authority,
        "authority_class": s.authority_class,
        "authority_text": s.authority_text,
        "baseline_status": s.baseline_status,
        "activation_status": s.activation_status,
        "origin": s.origin,
        "institution_specific": s.institution_id is not None,
        "institution_id": str(s.institution_id) if s.institution_id else None,
    }


def _coverage_warnings(cov: dict | None, acquisition_status: str | None = None) -> list[str]:
    w: list[str] = []
    if acquisition_status and acquisition_status != "acquired":
        w.append(f"Document not acquired ({acquisition_status}).")
    if cov is None:
        return w + ["No successful extraction: the text of this version is not searchable."]
    if cov.get("type") == "pdf":
        missing = cov.get("pages_needing_ocr_or_manual_reading") or []
        if missing:
            w.append(
                f"{len(missing)} of {cov.get('pages_total')} PDF pages have no usable text layer (scanned or "
                "outlined text) and are NOT covered; OCR is not authorised - read the original."
            )
    if cov.get("passages_needing_manual_verification"):
        w.append(f"{cov['passages_needing_manual_verification']} passages are flagged for manual verification.")
    return w


def _version_view(db: Session, v: KbDocumentVersion, d: KbDocument) -> dict:
    run = _latest_run(db, v.id)
    cov = run.coverage if run else None
    return {
        "id": str(v.id),
        "document_id": str(d.id),
        "document_key": d.document_key,
        "document_title": d.title,
        "version_label": v.version_label,
        "sha256": v.sha256,
        "byte_size": v.byte_size,
        "media_type": v.media_type,
        "original_filename": v.original_filename,
        "retrieved_at": _iso(v.retrieved_at),
        "retrieval_url": v.retrieval_url,
        "retrieval_method": v.retrieval_method,
        "publication_info": v.publication_info,
        "effective_info": v.effective_info,
        "lifecycle_status": v.lifecycle_status,
        "supersedes_version_id": str(v.supersedes_version_id) if v.supersedes_version_id else None,
        "historical_sha256_match": v.historical_sha256_match,
        "registered_at": _iso(v.registered_at),
        "extraction": None
        if run is None
        else {
            "run_id": str(run.id),
            "extractor": run.extractor,
            "extractor_version": run.extractor_version,
            "chunker_version": run.chunker_version,
            "finished_at": _iso(run.finished_at),
            "coverage": cov,
        },
        "coverage_warnings": _coverage_warnings(cov, d.acquisition_status),
    }


# --- sources ---------------------------------------------------------------------------------------
@router.get("/sources")
def list_sources(
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    authority_class: str | None = Query(default=None, max_length=24),
    ingested: bool | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    scope = _scope(request, principal)
    stmt = select(KbSource).where(
        or_(KbSource.institution_id.is_(None), KbSource.institution_id.in_(list(scope.institutions)))
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                KbSource.title.ilike(like),
                KbSource.register_id.ilike(like),
                KbSource.source_key.ilike(like),
                KbSource.issuing_authority.ilike(like),
            )
        )
    if authority_class:
        stmt = stmt.where(KbSource.authority_class == authority_class)
    has_version = (
        select(KbDocumentVersion.id)
        .join(KbDocument, KbDocument.id == KbDocumentVersion.document_id)
        .where(KbDocument.source_id == KbSource.id)
        .exists()
    )
    if ingested is True:
        stmt = stmt.where(has_version)
    elif ingested is False:
        stmt = stmt.where(~has_version)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.add_columns(has_version.label("has_version"))
        .order_by(KbSource.register_id.is_(None), KbSource.register_id, KbSource.source_key)
        .offset(offset)
        .limit(limit)
    ).all()
    return {
        "total": total,
        "items": [_source_brief(s) | {"has_ingested_version": bool(hv)} for s, hv in rows],
        "authority_classes": list(AUTHORITY_CLASSES),
    }


@router.get("/sources/{source_id}")
def get_source(
    source_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    scope = _scope(request, principal)
    s = _get_visible(db, KbSource, source_id, scope)
    docs = (
        db.execute(select(KbDocument).where(KbDocument.source_id == s.id).order_by(KbDocument.document_key))
        .scalars()
        .all()
    )
    documents = []
    for d in docs:
        vers = (
            db.execute(
                select(KbDocumentVersion)
                .where(KbDocumentVersion.document_id == d.id)
                .order_by(KbDocumentVersion.registered_at.desc())
            )
            .scalars()
            .all()
        )
        documents.append(
            {
                "id": str(d.id),
                "document_key": d.document_key,
                "title": d.title,
                "form_key": d.form_key,
                "representation": d.representation,
                "historical_ref": d.historical_ref,
                "official_url": d.official_url,
                "acquisition_status": d.acquisition_status,
                "acquisition_note": d.acquisition_note,
                "versions": [_version_view(db, v, d) for v in vers],
                "coverage_warnings": [] if vers else _coverage_warnings(None, d.acquisition_status),
            }
        )
    events = (
        db.execute(
            select(KbSourceStatusEvent).where(KbSourceStatusEvent.source_id == s.id).order_by(KbSourceStatusEvent.id)
        )
        .scalars()
        .all()
    )
    return _source_brief(s) | {
        "official_url": s.official_url,
        "publication_info": s.publication_info,
        "effective_info": s.effective_info,
        "jurisdiction": s.jurisdiction,
        "version_history": s.version_history,
        "ext_group": s.ext_group,
        "applicable_categories": s.applicable_categories,
        "applicability_conditions": s.applicability_conditions,
        "superseded_provisions": s.superseded_provisions,
        "related_requirement_ids": s.related_requirement_ids,
        "outstanding_questions": s.outstanding_questions,
        "baseline_status_detail": s.baseline_status_detail,
        "notes": s.notes,
        "documents": documents,
        "status_history": [
            {
                "origin": e.origin,
                "batch": e.batch,
                "status": e.status,
                "access_result": e.access_result,
                "audit_status": e.audit_status,
                "recorded_at": _iso(e.recorded_at),
            }
            for e in events
        ],
        "notice": "Registry metadata as recorded in the baseline. Applicability is not determined by EthicLens in F3.",
    }


@router.get("/versions/{version_id}")
def get_version(
    version_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    scope = _scope(request, principal)
    v = _get_visible(db, KbDocumentVersion, version_id, scope)
    d = db.get(KbDocument, v.document_id)
    s = db.get(KbSource, d.source_id)
    return _version_view(db, v, d) | {"source": _source_brief(s)}


@router.get("/versions/{version_id}/passages")
def list_passages(
    version_id: uuid.UUID,
    request: Request,
    clause_ref: str | None = Query(default=None, max_length=64),
    page: int | None = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    scope = _scope(request, principal)
    v = _get_visible(db, KbDocumentVersion, version_id, scope)
    run = _latest_run(db, v.id)
    if run is None:
        return {"total": 0, "items": [], "coverage_warnings": _coverage_warnings(None)}
    stmt = select(KbPassage).where(KbPassage.run_id == run.id)
    if clause_ref:
        stmt = stmt.where(KbPassage.clause_ref == clause_ref.strip())
    if page is not None:
        stmt = stmt.where(KbPassage.pdf_page_start <= page, KbPassage.pdf_page_end >= page)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    ps = db.execute(stmt.order_by(KbPassage.seq).offset(offset).limit(limit)).scalars().all()
    views = kbsearch.hydrate(db, [p.id for p in ps])
    return {"total": total, "items": [views[p.id] for p in ps], "coverage_warnings": _coverage_warnings(run.coverage)}


@router.get("/passages/{passage_id}")
def get_passage(
    passage_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    scope = _scope(request, principal)
    p = _get_visible(db, KbPassage, passage_id, scope)
    view = kbsearch.hydrate(db, [p.id])[p.id]
    children = (
        db.execute(select(KbPassage.id).where(KbPassage.parent_id == p.id).order_by(KbPassage.part_index))
        .scalars()
        .all()
    )
    view["child_passage_ids"] = [str(c) for c in children]
    return view


@router.get("/versions/{version_id}/original")
def download_original(
    version_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    scope = _scope(request, principal)
    v = _get_visible(db, KbDocumentVersion, version_id, scope)
    try:
        data = _store(request).read_verified(v.sha256)
    except ChecksumMismatch:
        audit.write_independently(
            request.app.state.session_factory,
            principal.ctx,
            audit.security,
            event_type="kb.original.checksum_mismatch",
            outcome="failure",
            user_id=principal.user.id,
            details={"version_id": str(v.id)},
            correlation_id=client_meta(request).correlation_id,
        )
        raise AppError(
            "The preserved original failed its integrity check and is withheld.",
            code="checksum_mismatch",
            status_code=409,
        ) from None
    except (FileNotFoundError, ValueError):
        raise AppError("The preserved original is not available.", code="original_missing", status_code=404) from None
    if v.institution_id is not None:
        _audit(
            request,
            db,
            principal,
            action="kb.original.downloaded",
            outcome="success",
            institution_id=v.institution_id,
            object_type="kb_document_version",
            object_id=v.id,
        )
        db.commit()
    ext = "pdf" if v.media_type == "application/pdf" else "docx"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", v.original_filename.rsplit(".", 1)[0])[:80].strip("._") or "original"
    return Response(
        content=data,
        media_type=v.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe}.{ext}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, no-store",
            "X-Original-SHA256": v.sha256,
        },
    )


# --- search ----------------------------------------------------------------------------------------
class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    mode: str = Field(default="hybrid", pattern="^(keyword|semantic|hybrid)$")
    source_keys: list[str] = Field(default_factory=list, max_length=20)
    document_keys: list[str] = Field(default_factory=list, max_length=50)
    kinds: list[str] = Field(default_factory=list, max_length=10)
    lifecycle: list[str] = Field(default_factory=lambda: ["current"], max_length=5)
    authority_classes: list[str] = Field(default_factory=list, max_length=8)
    include_institution_content: bool = True
    limit: int = Field(default=10, ge=1, le=50)


@router.post("/search")
def search(
    body: SearchIn, request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    scope = _scope(request, principal)
    s = settings_of(request)
    if not set(body.lifecycle) <= {"current", "superseded", "draft", "unverified", "historical"}:
        raise AppError("Unknown lifecycle filter.", code="invalid_filter", status_code=422)
    filters = kbsearch.Filters(
        source_keys=tuple(body.source_keys),
        document_keys=tuple(body.document_keys),
        kinds=tuple(body.kinds),
        lifecycle=tuple(body.lifecycle),
        authority_classes=tuple(body.authority_classes),
        include_institution_content=body.include_institution_content,
    )
    provider = _provider(request) if body.mode != "keyword" else None
    if body.mode != "keyword" and provider is None:
        raise AppError(
            "Semantic retrieval is unavailable; keyword search still works.",
            code="embedding_unavailable",
            status_code=503,
        )
    req_ok = check(request, principal, "kb.requirement.read").allowed
    try:
        r = kbsearch.search(
            db,
            body.query,
            mode=body.mode,
            scope=scope,
            filters=filters,
            limit=min(body.limit, s.kb_max_results),
            candidate_k=s.kb_candidate_k,
            rrf_k=s.kb_rrf_k,
            provider=provider,
            weak_similarity=s.kb_weak_similarity,
            include_requirements=req_ok,
        )
    except kbsearch.RetrievalUnavailable as exc:
        raise AppError(
            "Semantic retrieval is unavailable; keyword search still works.", code=exc.code, status_code=503
        ) from None
    except ValueError as exc:
        raise AppError(str(exc), code="invalid_query", status_code=422) from None
    return {
        "mode": r.mode,
        "query": r.query,
        "evidence_state": r.evidence_state,
        "items": r.items,
        "exact_matches": r.exact_matches,
        "visible_passages": r.visible_passages,
        "timings_ms": r.timings_ms,
        "notes": r.notes,
        "score_note": kbsearch.SCORE_NOTE,
        "result_kind": "candidate_passages",
        "disclaimer": (
            "Candidate source passages only. Not an answer, an applicability decision or a compliance finding."
        ),
    }


# --- requirement baseline --------------------------------------------------------------------------
def _req_view(q: KbRequirement, link: KbRequirementLink | None) -> dict:
    return {
        "id": str(q.id),
        "req_id": q.req_id,
        "row_number": q.row_number,
        "status_text": q.status_text,
        "record_kind": q.record_kind,
        "obligation_type": q.obligation_type,
        "parent_req_id": q.parent_req_id,
        "superseded_by_text": q.superseded_by_text,
        "source_document_text": q.source_document_text,
        "source_resolution": q.source_resolution,
        "clause_ref": q.clause_ref,
        "printed_page": q.printed_page,
        "pdf_page": q.pdf_page,
        "statement": q.statement,
        "statement_kind": "baseline_paraphrase_not_source_text",
        "modal_verb": q.modal_verb,
        "classification": q.classification,
        "normative_strength": q.normative_strength,
        "applicability": q.applicability,
        "responsible": q.responsible,
        "legal_authority": q.legal_authority,
        "enforcement_level": q.enforcement_level,
        "added_in": q.added_in,
        "states": {
            "extraction": q.state_extraction,
            "interpretation": q.state_interpretation,
            "expert_validation": q.state_expert_validation,
            "implementation": q.state_implementation,
            "testing": q.state_testing,
            "activation": q.state_activation,
        },
        "link_status": link.status if link else None,
        "is_active_rule": False,
    }


@router.get("/requirements")
def list_requirements(
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    record_kind: str | None = Query(default=None, max_length=16),
    obligation_type: str | None = Query(default=None, max_length=48),
    link_status: str | None = Query(default=None, max_length=24),
    source_key: str | None = Query(default=None, max_length=80),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(request, principal, "kb.requirement.read", object_type="kb_requirement")
    imp = _latest_import(db, "RTM")
    if imp is None:
        return {"total": 0, "items": [], "notice": PROVISIONAL_NOTE}
    stmt = (
        select(KbRequirement, KbRequirementLink)
        .outerjoin(KbRequirementLink, KbRequirementLink.requirement_id == KbRequirement.id)
        .where(KbRequirement.import_id == imp.id)
    )
    if q:
        qs = q.strip()
        stmt = stmt.where(
            or_(
                KbRequirement.req_id.ilike(f"{qs}%"),
                KbRequirement.statement.ilike(f"%{qs}%"),
                KbRequirement.source_document_text.ilike(f"%{qs}%"),
            )
        )
    if record_kind:
        stmt = stmt.where(KbRequirement.record_kind == record_kind)
    if obligation_type:
        stmt = stmt.where(KbRequirement.obligation_type == obligation_type)
    if link_status:
        stmt = stmt.where(KbRequirementLink.status == link_status)
    if source_key:
        stmt = stmt.join(KbSource, KbSource.id == KbRequirement.source_id).where(KbSource.source_key == source_key)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(KbRequirement.row_number).offset(offset).limit(limit)).all()
    facets = {
        "record_kind": dict(
            db.execute(
                select(KbRequirement.record_kind, func.count())
                .where(KbRequirement.import_id == imp.id)
                .group_by(KbRequirement.record_kind)
            ).all()
        ),
        "link_status": dict(
            db.execute(
                select(KbRequirementLink.status, func.count())
                .join(KbRequirement, KbRequirement.id == KbRequirementLink.requirement_id)
                .where(KbRequirement.import_id == imp.id)
                .group_by(KbRequirementLink.status)
            ).all()
        ),
    }
    return {
        "total": total,
        "items": [_req_view(r, link) for r, link in rows],
        "facets": facets,
        "import": {"file": imp.source_file, "sha256": imp.source_sha256, "imported_at": _iso(imp.imported_at)},
        "notice": PROVISIONAL_NOTE,
    }


@router.get("/requirements/{req_id}")
def get_requirement(
    req_id: str, request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    authorize(request, principal, "kb.requirement.read", object_type="kb_requirement")
    scope = kbsearch.Scope(
        global_content=check(request, principal, "kb.source.read").allowed,
        institutions=_readable_institutions(request, principal),
    )
    imp = _latest_import(db, "RTM")
    q = (
        None
        if imp is None
        else db.execute(
            select(KbRequirement)
            .where(KbRequirement.import_id == imp.id, KbRequirement.req_id == req_id.strip().upper())
            .order_by(KbRequirement.row_number)
        )
        .scalars()
        .first()
    )
    if q is None:
        raise _nf()
    link = db.execute(select(KbRequirementLink).where(KbRequirementLink.requirement_id == q.id)).scalars().first()
    out = _req_view(q, link)
    out["link"] = (
        None if link is None else {"status": link.status, "linker_version": link.linker_version, "detail": link.detail}
    )
    out["located_passage"] = None
    if link and link.passage_id:
        p = db.get(KbPassage, link.passage_id)
        if p is not None and (
            (p.institution_id is None and scope.global_content) or p.institution_id in scope.institutions
        ):
            out["located_passage"] = kbsearch.hydrate(db, [p.id]).get(p.id)
    src = db.get(KbSource, q.source_id) if q.source_id else None
    out["source"] = _source_brief(src) if src else None
    out["children"] = [
        {"req_id": c.req_id, "record_kind": c.record_kind}
        for c in db.execute(
            select(KbRequirement)
            .where(KbRequirement.import_id == imp.id, KbRequirement.parent_req_id == q.req_id)
            .order_by(KbRequirement.row_number)
        ).scalars()
    ]
    out["notice"] = PROVISIONAL_NOTE + " Link status records only where the stated location was found in the source."
    return out


@router.get("/delta-records")
def list_delta_records(
    request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    authorize(request, principal, "kb.requirement.read", object_type="kb_delta_record")
    out = []
    for ds in ("Source_Audit_Delta", "Remaining_Blockers"):
        imp = _latest_import(db, ds)
        if imp is None:
            continue
        for r in db.execute(
            select(KbDeltaRecord).where(KbDeltaRecord.import_id == imp.id).order_by(KbDeltaRecord.record_id)
        ).scalars():
            out.append(
                {
                    "dataset": r.dataset,
                    "record_id": r.record_id,
                    "operation": r.operation,
                    "source_ref": r.source_ref,
                    "summary": r.summary,
                    "verification_status": r.verification_status,
                    "reconciliation": r.reconciliation,
                }
            )
    return {"items": out, "notice": "Provisional records: proposed updates are recorded, NOT applied."}


# --- evidence verification ---------------------------------------------------------------------------
class EvidenceIn(BaseModel):
    passage_id: uuid.UUID | None = None
    passage_uid: str | None = Field(default=None, max_length=32)
    quote: str | None = Field(default=None, max_length=evidence.MAX_QUOTE_CHARS)
    pdf_page: int | None = Field(default=None, ge=1, le=100000)
    printed_page: str | None = Field(default=None, max_length=16)
    clause_ref: str | None = Field(default=None, max_length=64)


@router.post("/evidence/verify")
def verify_evidence(
    body: EvidenceIn, request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    scope = _scope(request, principal)
    if body.passage_id is None and not body.passage_uid:
        raise AppError("Cite a passage (passage_id or passage_uid).", code="citation_required", status_code=422)
    c = evidence.Citation(
        passage_id=body.passage_id,
        passage_uid=body.passage_uid,
        quote=body.quote,
        pdf_page=body.pdf_page,
        printed_page=body.printed_page,
        clause_ref=body.clause_ref,
    )
    # institution content the caller may not read must behave exactly like a nonexistent citation
    p = evidence._resolve(db, c)
    if p is not None and not _visible_inst(scope, p.institution_id):
        c = evidence.Citation(passage_uid="\x00invisible", quote=body.quote)
    return evidence.verify(db, c)


# --- management: jobs and institution documents ------------------------------------------------------
def _manage_scope(request: Request, p: Principal) -> tuple[bool, frozenset]:
    glob = check(request, p, "kb.global.manage").allowed
    insts = _readable_institutions(request, p, "kb.institution.manage")
    if not glob and not insts:
        raise deny(request, p, action="authz:kb.manage", reason="no_permission", object_type="kb_ingest_job")
    return glob, insts


def _job_view(j: KbIngestJob, d: KbDocument | None) -> dict:
    return {
        "id": str(j.id),
        "version_id": str(j.version_id),
        "document_key": d.document_key if d else None,
        "institution_id": str(j.institution_id) if j.institution_id else None,
        "kind": j.kind,
        "status": j.status,
        "stage": j.stage,
        "attempts": j.attempts,
        "max_attempts": j.max_attempts,
        "error_code": j.error_code,
        "error_message": j.error_message,
        "created_at": _iso(j.created_at),
        "updated_at": _iso(j.updated_at),
        "finished_at": _iso(j.finished_at),
        "result_summary": {
            k: j.result.get(k) for k in ("reused", "embedded_now", "embeddable_passages") if k in j.result
        },
    }


@router.get("/jobs")
def list_jobs(
    request: Request,
    status: str | None = Query(default=None, pattern="^(queued|running|succeeded|failed|cancelled)$"),
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    glob, insts = _manage_scope(request, principal)
    conds = []
    if glob:
        conds.append(KbIngestJob.institution_id.is_(None))
    if insts:
        conds.append(KbIngestJob.institution_id.in_(list(insts)))
    stmt = (
        select(KbIngestJob, KbDocument)
        .join(KbDocumentVersion, KbDocumentVersion.id == KbIngestJob.version_id)
        .join(KbDocument, KbDocument.id == KbDocumentVersion.document_id)
        .where(or_(*conds))
    )
    if status:
        stmt = stmt.where(KbIngestJob.status == status)
    rows = db.execute(stmt.order_by(KbIngestJob.created_at.desc()).limit(limit)).all()
    counts = dict(
        db.execute(select(KbIngestJob.status, func.count()).where(or_(*conds)).group_by(KbIngestJob.status)).all()
    )
    return {
        "items": [_job_view(j, d) for j, d in rows],
        "counts": counts,
        "note": "Jobs are processed by the knowledge worker (python -m app.cli kb-worker).",
    }


class JobIn(BaseModel):
    kind: str = Field(pattern="^(extract_index|embed)$")


@router.post("/versions/{version_id}/jobs", status_code=201)
def queue_job(
    version_id: uuid.UUID,
    body: JobIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    v = db.get(KbDocumentVersion, version_id)
    if v is None:
        raise _nf()
    if v.institution_id is None:
        authorize(request, principal, "kb.global.manage", object_type="kb_document_version", object_id=v.id)
        mode = "global"
    else:
        if v.institution_id not in _readable_institutions(request, principal, "kb.institution.manage"):
            # do not reveal another institution's version: same answer as a missing one
            raise deny(
                request,
                principal,
                action="authz:kb.institution.manage",
                reason="no_permission",
                institution_id=v.institution_id,
                object_type="kb_document_version",
                object_id=v.id,
                message=NOT_FOUND,
                status_code=404,
                code="not_found",
            )
        authorize(
            request,
            principal,
            "kb.institution.manage",
            institution_id=v.institution_id,
            object_type="kb_document_version",
            object_id=v.id,
        )
        mode = "tenant"
    _write_mode(db, principal, mode)
    job = ingest.enqueue(db, v.id, body.kind, institution_id=v.institution_id, created_by=principal.user.id)
    _audit(
        request,
        db,
        principal,
        action="kb.job.queued",
        outcome="success",
        institution_id=v.institution_id,
        object_type="kb_ingest_job",
        object_id=job.id,
        details={"kind": body.kind, "version_id": str(v.id)},
    )
    db.commit()
    return _job_view(job, db.get(KbDocument, v.document_id))


@router.post("/institutions/{institution_id}/documents", status_code=201)
async def register_institution_document(
    institution_id: uuid.UUID,
    request: Request,
    title: str = Query(min_length=3, max_length=200),
    filename: str = Query(min_length=1, max_length=200),
    version_label: str = Query(min_length=1, max_length=80),
    source_id: uuid.UUID | None = None,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    """Register an institution-specific document (SOP, policy) as a new immutable version.

    The request body is the raw file (PDF or DOCX; signature-checked, size-limited). Identical
    bytes under the same document are never duplicated. Extraction is queued for the worker."""
    authorize(request, principal, "kb.institution.manage", institution_id=institution_id, object_type="kb_source")
    inst = db.get(Institution, institution_id)
    if inst is None:
        raise _nf()
    s = settings_of(request)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > s.kb_max_file_bytes:
            raise AppError("File exceeds the size limit.", code="too_large", status_code=413)
    try:
        detected = detect(bytes(data), max_bytes=s.kb_max_file_bytes)
    except UnsupportedFile as exc:
        _audit(
            request,
            db,
            principal,
            action="kb.institution_document.rejected",
            outcome="failure",
            institution_id=inst.id,
            object_type="kb_source",
            details={"reason": exc.code},
        )
        db.commit()
        raise AppError(str(exc), code=exc.code, status_code=422) from None
    _write_mode(db, principal, "tenant")
    if source_id is not None:
        src = db.get(KbSource, source_id)
        if src is None or src.institution_id != inst.id:
            raise _nf()
    else:
        src = KbSource(
            source_key=f"inst:{inst.code}:{uuid.uuid4().hex[:12]}",
            institution_id=inst.id,
            origin="institution",
            title=title.strip(),
            issuing_authority=inst.name,
            authority_class="institutional",
            authority_text="Institution document (registered by a knowledge steward); not an official source",
        )
        db.add(src)
        db.flush()
    doc = db.execute(select(KbDocument).where(KbDocument.source_id == src.id)).scalars().first()
    if doc is None:
        doc = KbDocument(
            source_id=src.id,
            institution_id=inst.id,
            document_key=f"{src.source_key}:{detected.kind}",
            title=title.strip(),
            representation=detected.kind,
            acquisition_status="acquired",
        )
        db.add(doc)
        db.flush()
    sha = _store(request).put(bytes(data))
    existing = db.execute(
        select(KbDocumentVersion).where(KbDocumentVersion.document_id == doc.id, KbDocumentVersion.sha256 == sha)
    ).scalar_one_or_none()
    if existing is not None:
        db.rollback()
        return {"duplicate": True, "version_id": str(existing.id), "sha256": sha, "source_id": str(src.id)}
    prev = (
        db.execute(
            select(KbDocumentVersion).where(
                KbDocumentVersion.document_id == doc.id, KbDocumentVersion.lifecycle_status == "current"
            )
        )
        .scalars()
        .first()
    )
    v = KbDocumentVersion(
        document_id=doc.id,
        institution_id=inst.id,
        version_label=version_label.strip(),
        sha256=sha,
        byte_size=len(data),
        media_type=detected.media_type,
        original_filename=filename.strip(),
        retrieval_method="institution_upload",
        acquisition_record={"uploaded_by": str(principal.user.id)},
        lifecycle_status="current",
        supersedes_version_id=prev.id if prev else None,
        registered_by=principal.user.id,
    )
    db.add(v)
    try:
        db.flush()
        if prev is not None:
            prev.lifecycle_status = "superseded"  # guarded transition (trigger); history is kept
            db.flush()
        db.add(
            KbSourceStatusEvent(
                source_id=src.id,
                institution_id=inst.id,
                origin="institution_upload",
                access_result="Original preserved; extraction queued",
                detail={"version_id": str(v.id), "sha256": sha},
            )
        )
        job = ingest.enqueue(db, v.id, "extract_index", institution_id=inst.id, created_by=principal.user.id)
        _audit(
            request,
            db,
            principal,
            action="kb.institution_document.registered",
            outcome="success",
            institution_id=inst.id,
            object_type="kb_document_version",
            object_id=v.id,
            details={
                "source_id": str(src.id),
                "sha256": sha,
                "bytes": len(data),
                "media_type": detected.media_type,
                "supersedes": str(prev.id) if prev else None,
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError("The document conflicts with an existing record.", code="conflict", status_code=409) from None
    return {
        "duplicate": False,
        "version_id": str(v.id),
        "sha256": sha,
        "source_id": str(src.id),
        "job_id": str(job.id),
        "superseded_version_id": str(prev.id) if prev else None,
    }


@router.get("/status")
def kb_status(request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    """Corpus overview and capability state for the workspace header."""
    scope = _scope(request, principal)
    provider = _provider(request)
    vis = or_(KbPassage.institution_id.is_(None), KbPassage.institution_id.in_(list(scope.institutions)))
    return {
        "passages_visible": db.execute(select(func.count()).select_from(KbPassage).where(vis)).scalar_one(),
        "sources_visible": db.execute(
            select(func.count())
            .select_from(KbSource)
            .where(or_(KbSource.institution_id.is_(None), KbSource.institution_id.in_(list(scope.institutions))))
        ).scalar_one(),
        "semantic_available": provider is not None,
        "embedding_model": provider.spec.config_key if provider else None,
        "can_read_requirements": check(request, principal, "kb.requirement.read").allowed,
        "can_manage_global": check(request, principal, "kb.global.manage").allowed,
        "manageable_institutions": sorted(
            str(i) for i in _readable_institutions(request, principal, "kb.institution.manage")
        ),
        "readable_institutions": sorted(str(i) for i in scope.institutions),
        "known_coverage_limits": [
            "ICMR 2026 single-ethics-review guidelines: most pages (14-54) are scanned images; OCR is not "
            "authorised, so that text is not searchable.",
            "Common Forms 'FullWORD' bundle refused by the safety guard (1,824 embedded ActiveX parts); the per-form "
            "files are ingested instead.",
            "The ICMR-hosted Common_Forms.pdf could not be retrieved (DNS failure at acquisition time).",
        ],
    }
