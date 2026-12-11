"""Ingestion pipeline and persistent job worker.

Stages for one document version (job kind ``extract_index``):
  1. verify the preserved original against its recorded SHA-256 (refuse on mismatch)
  2. validate the file signature and limits
  3. extract in the resource-limited child process
  4. in ONE transaction: units (raw + normalised text), structure-aware passages with BM25 term
     statistics, coverage summary, run -> succeeded. A crash anywhere rolls the whole stage back;
     the stale 'running' run is marked failed('interrupted') on retry. Re-running an already
     succeeded (version, pipeline) is a no-op (idempotent).
Job kind ``embed`` embeds passages that have no embedding for the active configuration, in
small committed batches, so it resumes exactly where an interruption left it.

Workers claim jobs through ``kb_claim_job`` (SECURITY DEFINER, lease-based) and then act under the
job's own tenant context - RLS still governs every write.
"""

from __future__ import annotations

import hashlib
import json
import socket
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.ai.embeddings import EmbeddingProvider, EmbeddingUnavailable
from app.core.config import Settings
from app.db.session import TenantContext, set_tenant_context
from app.modules.knowledge import bm25, chunking
from app.modules.knowledge.extract import docx as docx_mod
from app.modules.knowledge.extract import pdf as pdf_mod
from app.modules.knowledge.extract.filetypes import UnsupportedFile, detect
from app.modules.knowledge.extract.runner import ExtractionError, Limits, extract
from app.modules.knowledge.models import (
    KbDocument,
    KbDocumentVersion,
    KbEmbedding,
    KbEmbeddingConfig,
    KbExtractionRun,
    KbIngestJob,
    KbPassage,
    KbSourceStatusEvent,
    KbUnit,
)
from app.modules.knowledge.store import ChecksumMismatch, OriginalStore
from app.modules.knowledge.textnorm import NORMALIZER_VERSION, normalize


class IngestError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def context_for(institution_id: uuid.UUID | None) -> TenantContext:
    if institution_id is None:
        return TenantContext(kb_write="global")
    return TenantContext(tenant_ids=(institution_id,), kb_write="tenant")


def limits_from(s: Settings) -> Limits:
    return Limits(
        max_pages=s.kb_max_pdf_pages,
        memory_mb=s.kb_extract_memory_mb,
        cpu_s=s.kb_extract_cpu_s,
        timeout_s=s.kb_extract_timeout_s,
        max_uncompressed=s.kb_docx_max_uncompressed_bytes,
    )


def pipeline_params(kind: str, token_model: str, s: Settings) -> dict:
    return {
        "extractor": pdf_mod.EXTRACTOR if kind == "pdf" else docx_mod.EXTRACTOR,
        "extractor_version": pdf_mod.EXTRACTOR_VERSION if kind == "pdf" else docx_mod.EXTRACTOR_VERSION,
        "chunker_version": chunking.CHUNKER_VERSION,
        "normalizer_version": NORMALIZER_VERSION,
        "bm25_tokenizer_version": bm25.TOKENIZER_VERSION,
        "token_model": token_model,
        "max_tokens": s.embedding_max_tokens,
        "paragraph_target_tokens": 256,
    }


def pipeline_key(params: dict) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:32]


@dataclass
class ExtractResult:
    run_id: uuid.UUID
    reused: bool
    coverage: dict


def _coverage_pdf(units: list[dict], passages: list[chunking.Passage]) -> dict:
    q = Counter(u["quality"] for u in units)
    covered = set()
    for p in passages:
        if p.pdf_page_start:
            covered.update(range(p.pdf_page_start, p.pdf_page_end + 1))
    text_pages = [
        u["pdf_page"] for u in units if u["quality"] in ("ok", "low_quality", "mostly_image") and u["raw_text"].strip()
    ]
    ref_numbers = {p.clause_ref for p in passages if p.kind == "reference"}
    markers = sorted({m for p in passages for m in p.reference_markers}, key=int)
    return {
        "type": "pdf",
        "pages_total": len(units),
        "pages_quality": dict(sorted(q.items())),
        "pages_with_text": len(text_pages),
        "pages_without_text": [u["pdf_page"] for u in units if not u["raw_text"].strip()],
        "pages_scanned_or_image": [u["pdf_page"] for u in units if u["quality"] in ("scanned_image", "mostly_image")],
        "pages_vector_outlines_no_text_layer": [u["pdf_page"] for u in units if u["quality"] == "vector_outlines"],
        "pages_needing_ocr_or_manual_reading": [
            u["pdf_page"]
            for u in units
            if u["quality"] in ("scanned_image", "mostly_image", "vector_outlines", "image_partial")
        ],
        "pages_low_quality": [u["pdf_page"] for u in units if u["quality"] == "low_quality"],
        "pages_with_tables": [u["pdf_page"] for u in units if u["flags"].get("tables")],
        "printed_page_labels": sum(1 for u in units if u.get("printed_page")),
        "text_pages_covered_by_passages": len(covered & set(text_pages)),
        "text_pages_not_covered": sorted(set(text_pages) - covered),
        "page_text_coverage_ratio": round(len(covered & set(text_pages)) / len(units), 4) if units else 0.0,
        "passages": len(passages),
        "passages_by_kind": dict(sorted(Counter(p.kind for p in passages).items())),
        "passages_needing_manual_verification": sum(p.needs_manual_verification for p in passages),
        "long_provisions_split": sum(1 for p in passages if not p.embed),
        "reference_markers": len(markers),
        "reference_markers_unresolved": [m for m in markers if m not in ref_numbers],
    }


def _coverage_docx(units: list[dict], passages: list[chunking.Passage], doc_info: dict) -> dict:
    nonempty = [u for u in units if u["raw_text"].strip()]
    covered = {seg[0] for p in passages for seg in p.segments}
    return {
        "type": "docx",
        "units_total": len(units),
        "units_by_type": dict(sorted(Counter(u["unit_type"] for u in units).items())),
        "units_with_text": len(nonempty),
        "units_with_text_covered": len(covered & {u["seq"] for u in nonempty}),
        "units_with_text_not_covered": sorted({u["seq"] for u in nonempty} - covered),
        "passages": len(passages),
        "passages_by_kind": dict(sorted(Counter(p.kind for p in passages).items())),
        "passages_needing_manual_verification": sum(p.needs_manual_verification for p in passages),
        "external_relationships_not_followed": doc_info.get("external_relationships", []),
        "warnings": doc_info.get("warnings", []),
        "page_numbers": "not applicable (DOCX has no fixed pages; locations are paragraph/table/row/cell)",
    }


def extract_and_index(
    db: Session,
    s: Settings,
    store: OriginalStore,
    version_id: uuid.UUID,
    *,
    count_tokens: Callable[[str], int],
    token_model: str,
) -> ExtractResult:
    v = db.get(KbDocumentVersion, version_id)
    if v is None:
        raise IngestError("version_not_found", "Document version not found or not visible.")
    doc = db.get(KbDocument, v.document_id)
    try:
        path = store.verified_path(v.sha256)
    except ChecksumMismatch as exc:
        raise IngestError("checksum_mismatch", "Preserved original does not match its recorded SHA-256.") from exc
    except FileNotFoundError as exc:
        raise IngestError("original_missing", "Preserved original is missing from the store.") from exc
    data = path.read_bytes()
    try:
        detected = detect(data, max_bytes=s.kb_max_file_bytes)
    except UnsupportedFile as exc:
        raise IngestError(exc.code, str(exc)) from exc
    if detected.media_type != v.media_type:
        raise IngestError("media_type_mismatch", "Recorded media type does not match the file signature.")
    params = pipeline_params(detected.kind, token_model, s)
    key = pipeline_key(params)
    done = db.execute(
        select(KbExtractionRun).where(
            KbExtractionRun.version_id == v.id,
            KbExtractionRun.pipeline_key == key,
            KbExtractionRun.status == "succeeded",
        )
    ).scalar_one_or_none()
    if done is not None:
        return ExtractResult(done.id, True, done.coverage)
    # interrupted earlier attempts are closed, never resumed half-written
    db.execute(
        update(KbExtractionRun)
        .where(
            KbExtractionRun.version_id == v.id, KbExtractionRun.pipeline_key == key, KbExtractionRun.status == "running"
        )
        .values(status="failed", error_code="interrupted", finished_at=func.now())
    )
    run = KbExtractionRun(
        version_id=v.id,
        institution_id=v.institution_id,
        pipeline_key=key,
        extractor=params["extractor"],
        extractor_version=params["extractor_version"],
        chunker_version=chunking.CHUNKER_VERSION,
        params=params,
        status="running",
    )
    db.add(run)
    db.commit()
    run_id = run.id
    try:
        out = extract(path, detected.kind, limits_from(s))
    except ExtractionError as exc:
        db.execute(
            update(KbExtractionRun)
            .where(KbExtractionRun.id == run_id)
            .values(status="failed", error_code=exc.code[:48], finished_at=func.now())
        )
        db.commit()
        raise IngestError(exc.code, str(exc)) from exc
    units = out["units"]
    for i, u in enumerate(units):
        u["seq"] = i
    raw_by_unit = {u["seq"]: u["raw_text"] for u in units}
    try:
        if detected.kind == "pdf":
            lines = chunking.pdf_lines(units)
            guideline = any(chunking._SECTION.match(ln.text.strip()) for ln in lines)
            blocks = chunking.pdf_blocks(lines, guideline_structure=guideline)
        else:
            guideline = False
            blocks = chunking.docx_blocks(units)
        passages = chunking.build_passages(
            blocks,
            raw_by_unit,
            version_sha256=v.sha256,
            count_tokens=count_tokens,
            max_tokens=s.embedding_max_tokens,
            paragraph_target_tokens=params["paragraph_target_tokens"],
            token_model=token_model,
            pipeline=key,
        )
        for u in units:
            db.add(
                KbUnit(
                    run_id=run_id,
                    institution_id=v.institution_id,
                    seq=u["seq"],
                    unit_type=u["unit_type"],
                    pdf_page=u.get("pdf_page"),
                    printed_page=u.get("printed_page"),
                    printed_page_method=u.get("printed_page_method"),
                    docx_block=u.get("block"),
                    table_index=u.get("table_index"),
                    table_row=u.get("row"),
                    table_col=u.get("col"),
                    style=u.get("style"),
                    raw_text=u["raw_text"],
                    raw_sha256=chunking.sha256_text(u["raw_text"]),
                    norm_text=normalize(u["raw_text"]).text,
                    quality=u["quality"],
                    flags={
                        **u.get("flags", {}),
                        **(
                            {"printed_page_candidates": u["printed_page_candidates"]}
                            if u.get("printed_page_candidates")
                            else {}
                        ),
                    },
                )
            )
        db.flush()
        uid_to_id: dict[str, uuid.UUID] = {}
        for p in passages:
            pid = uuid.uuid4()
            uid_to_id[p.uid] = pid
            tf, n = bm25.term_frequencies((p.context + "\n" if p.context else "") + p.text)
            db.add(
                KbPassage(
                    id=pid,
                    passage_uid=p.uid,
                    run_id=run_id,
                    version_id=v.id,
                    document_id=doc.id,
                    source_id=doc.source_id,
                    institution_id=v.institution_id,
                    seq=p.seq,
                    parent_id=uid_to_id.get(p.parent_uid) if p.parent_uid else None,
                    part_index=p.part_index,
                    kind=p.kind,
                    clause_ref=p.clause_ref,
                    heading=p.heading,
                    section_path=p.section_path,
                    context=p.context,
                    passage_text=p.text,
                    text_sha256=p.text_sha256,
                    segments=p.segments,
                    pdf_page_start=p.pdf_page_start,
                    pdf_page_end=p.pdf_page_end,
                    printed_page_start=p.printed_page_start,
                    printed_page_end=p.printed_page_end,
                    docx_location=p.docx_location,
                    token_count=p.token_count,
                    embed=p.embed,
                    reference_markers=p.reference_markers,
                    needs_manual_verification=p.needs_manual_verification,
                    verification_reasons=p.verification_reasons,
                    chunker_version=chunking.CHUNKER_VERSION,
                    tokenizer_version=bm25.TOKENIZER_VERSION,
                    bm25_tf=tf,
                    bm25_len=n,
                )
            )
        coverage = (
            _coverage_pdf(units, passages)
            if detected.kind == "pdf"
            else _coverage_docx(units, passages, out["document"])
        )
        coverage["guideline_structure_detected"] = guideline
        raw_sha = hashlib.sha256("\x1e".join(u["raw_text"] for u in units).encode()).hexdigest()
        db.execute(
            update(KbExtractionRun)
            .where(KbExtractionRun.id == run_id)
            .values(
                status="succeeded",
                coverage=coverage,
                document_info=out["document"],
                raw_sha256=raw_sha,
                finished_at=func.now(),
            )
        )
        db.add(
            KbSourceStatusEvent(
                source_id=doc.source_id,
                institution_id=v.institution_id,
                origin="ingestion:F3",
                status=None,
                access_result=f"Original preserved (SHA-256 {v.sha256[:12]}…); text extracted by {params['extractor']}",
                audit_status=_coverage_sentence(coverage),
                detail={"version_id": str(v.id), "document_key": doc.document_key, "run_id": str(run_id)},
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return ExtractResult(run_id, False, coverage)


def _coverage_sentence(c: dict) -> str:
    if c["type"] == "pdf":
        return (
            f"Machine-readable text on {c['pages_with_text']}/{c['pages_total']} PDF pages; "
            f"{len(c['pages_needing_ocr_or_manual_reading'])} pages without a usable text layer "
            "need OCR or manual reading; "
            f"{c['passages']} passages ({c['passages_needing_manual_verification']} flagged for manual verification). "
            "Extraction only - not interpretation, validation or activation."
        )
    return (
        f"{c['units_with_text']} DOCX text units, {c['passages']} passages "
        f"({c['passages_needing_manual_verification']} flagged). Extraction only - not interpretation or activation."
    )


# ------------------------------------------------------------------------------ embeddings


def ensure_embedding_config(db: Session, provider: EmbeddingProvider) -> KbEmbeddingConfig:
    sp = provider.spec
    cfg = db.execute(
        select(KbEmbeddingConfig).where(KbEmbeddingConfig.config_key == sp.config_key)
    ).scalar_one_or_none()
    if cfg is None:
        cfg = KbEmbeddingConfig(
            config_key=sp.config_key,
            provider=sp.provider,
            model_repo=sp.model_repo,
            revision=sp.revision,
            dimensions=sp.dimensions,
            normalize=sp.normalize,
            pooling=sp.pooling,
            max_seq_length=sp.max_seq_length,
            query_instruction=sp.query_instruction,
            weights_sha256=sp.weights_sha256,
        )
        db.add(cfg)
        db.flush()
    return cfg


def embed_version(db: Session, provider: EmbeddingProvider, version_id: uuid.UUID, *, batch: int = 64) -> dict:
    cfg = db.execute(
        select(KbEmbeddingConfig).where(KbEmbeddingConfig.config_key == provider.spec.config_key)
    ).scalar_one_or_none()
    if cfg is None:
        raise IngestError("embedding_config_missing", "Embedding configuration is not registered.")
    done = 0
    while True:
        rows = db.execute(
            select(KbPassage.id, KbPassage.context, KbPassage.passage_text, KbPassage.institution_id)
            .where(KbPassage.version_id == version_id, KbPassage.embed.is_(True))
            .where(
                ~select(KbEmbedding.passage_id)
                .where(KbEmbedding.passage_id == KbPassage.id, KbEmbedding.config_id == cfg.id)
                .exists()
            )
            .order_by(KbPassage.seq)
            .limit(batch)
        ).all()
        if not rows:
            break
        inputs = [(r.context + "\n" if r.context else "") + r.passage_text for r in rows]
        vecs = provider.embed_documents(inputs)
        for r, inp, vec in zip(rows, inputs, vecs, strict=True):
            db.add(
                KbEmbedding(
                    passage_id=r.id,
                    config_id=cfg.id,
                    institution_id=r.institution_id,
                    input_sha256=chunking.sha256_text(inp),
                    embedding=vec,
                )
            )
        db.commit()
        done += len(rows)
    total = db.execute(
        select(func.count()).select_from(KbPassage).where(KbPassage.version_id == version_id, KbPassage.embed.is_(True))
    ).scalar_one()
    return {"embedded_now": done, "embeddable_passages": total, "config_key": cfg.config_key}


# ---------------------------------------------------------------------------------- jobs


def enqueue(
    db: Session, version_id: uuid.UUID, kind: str, *, institution_id: uuid.UUID | None, created_by: uuid.UUID | None
) -> KbIngestJob:
    existing = db.execute(
        select(KbIngestJob).where(
            KbIngestJob.version_id == version_id,
            KbIngestJob.kind == kind,
            KbIngestJob.status.in_(("queued", "running")),
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    job = KbIngestJob(
        version_id=version_id, kind=kind, institution_id=institution_id, created_by=created_by, status="queued"
    )
    db.add(job)
    db.flush()
    return job


def _finish(
    db: Session,
    job_id: uuid.UUID,
    *,
    status: str,
    result: dict | None = None,
    code: str | None = None,
    message: str | None = None,
) -> None:
    db.execute(
        update(KbIngestJob)
        .where(KbIngestJob.id == job_id)
        .values(
            status=status,
            result=result or {},
            error_code=code,
            error_message=(message or None) and message[:300],
            finished_at=func.now() if status in ("succeeded", "failed") else None,
            updated_at=func.now(),
            lease_owner=None,
            lease_expires_at=None,
            stage=None if status != "queued" else "retry",
        )
    )
    db.commit()


def run_one(
    sf: sessionmaker,
    s: Settings,
    store: OriginalStore,
    provider_factory: Callable[[], EmbeddingProvider],
    *,
    worker_id: str | None = None,
) -> dict | None:
    """Claim and process one job. Returns a summary, or None when the queue is empty."""
    worker_id = worker_id or f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
    with sf() as db:
        claimed = db.execute(
            text("SELECT * FROM kb_claim_job(:w, :l)"), {"w": worker_id, "l": s.kb_job_lease_s}
        ).first()
        db.commit()
    if claimed is None:
        return None
    job_id, inst, version_id, kind, attempts = claimed
    with sf() as db:
        set_tenant_context(db, context_for(inst))
        try:
            provider = provider_factory()
            if kind == "extract_index":
                res = extract_and_index(
                    db, s, store, version_id, count_tokens=provider.count_tokens, token_model=provider.spec.config_key
                )
                result = {"run_id": str(res.run_id), "reused": res.reused, "coverage": res.coverage}
                _finish(db, job_id, status="succeeded", result=result)
                set_tenant_context(db, context_for(inst))
                enqueue(db, version_id, "embed", institution_id=inst, created_by=None)
                db.commit()
            else:
                # the configuration row is global reference data: registered in its own global-mode
                # transaction, then the job continues under its own tenant context
                set_tenant_context(db, context_for(None))
                ensure_embedding_config(db, provider)
                db.commit()
                set_tenant_context(db, context_for(inst))
                result = embed_version(db, provider, version_id)
                _finish(db, job_id, status="succeeded", result=result)
            return {"job_id": str(job_id), "kind": kind, "status": "succeeded", "result": result}
        except (IngestError, EmbeddingUnavailable, ValueError) as exc:
            db.rollback()
            code = getattr(exc, "code", None) or (
                "embedding_unavailable" if isinstance(exc, EmbeddingUnavailable) else "invalid_input"
            )
            permanent = isinstance(exc, IngestError) and exc.code not in ("timeout", "killed_by_limit", "child_failed")
            set_tenant_context(db, context_for(inst))
            job = db.get(KbIngestJob, job_id)
            retry = not permanent and job is not None and job.attempts < job.max_attempts
            _finish(db, job_id, status="queued" if retry else "failed", code=code, message=str(exc))
            return {"job_id": str(job_id), "kind": kind, "status": "queued" if retry else "failed", "error": code}
        except Exception as exc:  # noqa: BLE001 - unexpected: recorded without content, retried within limits
            db.rollback()
            set_tenant_context(db, context_for(inst))
            job = db.get(KbIngestJob, job_id)
            retry = job is not None and job.attempts < job.max_attempts
            _finish(
                db, job_id, status="queued" if retry else "failed", code="internal_error", message=type(exc).__name__
            )
            return {
                "job_id": str(job_id),
                "kind": kind,
                "status": "queued" if retry else "failed",
                "error": "internal_error",
            }


def drain(
    sf: sessionmaker,
    s: Settings,
    store: OriginalStore,
    provider_factory,
    *,
    max_jobs: int = 1000,
    log: Callable[[dict], None] | None = None,
) -> list[dict]:
    out = []
    for _ in range(max_jobs):
        r = run_one(sf, s, store, provider_factory)
        if r is None:
            break
        out.append(r)
        if log:
            log(r)
    return out


def now_utc() -> datetime:
    return datetime.now().astimezone()
