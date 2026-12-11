"""Coverage / import / embedding report built from the database (evidence for F3)."""

from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.knowledge.models import (
    KbDeltaRecord,
    KbDocument,
    KbDocumentVersion,
    KbEmbedding,
    KbEmbeddingConfig,
    KbExtractionRun,
    KbFunctionalRequirement,
    KbImport,
    KbPassage,
    KbRequirement,
    KbRequirementLink,
    KbSource,
    KbSourceStatusEvent,
)


def build_report(db: Session) -> dict:
    rep: dict = {}
    srcs = db.execute(select(KbSource)).scalars().all()
    rep["sources"] = {
        "total": len(srcs),
        "by_origin": dict(Counter(s.origin for s in srcs)),
        "baseline_status": dict(Counter(s.baseline_status or "(not in Source_Status_Current)" for s in srcs)),
        "activation_status": dict(Counter(s.activation_status for s in srcs)),
        "status_events_by_origin": dict(
            db.execute(select(KbSourceStatusEvent.origin, func.count()).group_by(KbSourceStatusEvent.origin)).all()
        ),
    }
    docs = db.execute(select(KbDocument)).scalars().all()
    rep["documents"] = {
        "total": len(docs),
        "by_acquisition_status": dict(Counter(d.acquisition_status for d in docs)),
        "not_acquired": [
            {"document_key": d.document_key, "status": d.acquisition_status, "note": d.acquisition_note}
            for d in docs
            if d.acquisition_status != "acquired"
        ],
    }
    vers = db.execute(select(KbDocumentVersion, KbDocument).join(KbDocument)).all()
    rep["versions"] = {
        "total": len(vers),
        "by_lifecycle": dict(Counter(v.lifecycle_status for v, _ in vers)),
        "historical_checksum_match": dict(Counter(str(v.historical_sha256_match) for v, _ in vers)),
    }
    per_doc = []
    for v, d in sorted(vers, key=lambda x: x[1].document_key):
        run = (
            db.execute(
                select(KbExtractionRun)
                .where(KbExtractionRun.version_id == v.id, KbExtractionRun.status == "succeeded")
                .order_by(KbExtractionRun.finished_at.desc())
            )
            .scalars()
            .first()
        )
        emb = db.execute(
            select(func.count()).select_from(KbEmbedding).join(KbPassage).where(KbPassage.version_id == v.id)
        ).scalar_one()
        embeddable = db.execute(
            select(func.count()).select_from(KbPassage).where(KbPassage.version_id == v.id, KbPassage.embed.is_(True))
        ).scalar_one()
        per_doc.append(
            {
                "document_key": d.document_key,
                "title": d.title,
                "sha256": v.sha256,
                "bytes": v.byte_size,
                "historical_sha256_match": v.historical_sha256_match,
                "extraction": (run.coverage if run else None),
                "embedded": emb,
                "embeddable": embeddable,
                "failed_runs": db.execute(
                    select(func.count())
                    .select_from(KbExtractionRun)
                    .where(KbExtractionRun.version_id == v.id, KbExtractionRun.status == "failed")
                ).scalar_one(),
            }
        )
    rep["per_document"] = per_doc
    imps = db.execute(select(KbImport)).scalars().all()
    rep["imports"] = [
        {
            "dataset": i.dataset,
            "file": i.source_file,
            "sha256": i.source_sha256,
            "rows": i.row_count,
            "summary": i.summary,
        }
        for i in imps
    ]
    rq = db.execute(
        select(KbRequirement.record_kind, KbRequirement.obligation_type, KbRequirement.source_resolution)
    ).all()
    rep["requirements"] = {
        "total": len(rq),
        "by_record_kind": dict(Counter(r[0] for r in rq)),
        "by_obligation_type": dict(Counter(r[1] for r in rq)),
        "by_source_resolution": dict(Counter(r[2] for r in rq)),
        "state_activation": dict(Counter(str(x) for (x,) in db.execute(select(KbRequirement.state_activation)))),
        "links_by_status": dict(
            db.execute(select(KbRequirementLink.status, func.count()).group_by(KbRequirementLink.status)).all()
        ),
    }
    rep["functional_requirements"] = {
        "total": db.execute(select(func.count()).select_from(KbFunctionalRequirement)).scalar_one(),
        "by_allocation": {
            str(k): v
            for k, v in db.execute(
                select(KbFunctionalRequirement.allocation, func.count()).group_by(KbFunctionalRequirement.allocation)
            ).all()
        },
    }
    rep["delta_records"] = dict(
        (f"{a}:{b}", c)
        for a, b, c in db.execute(
            select(KbDeltaRecord.dataset, KbDeltaRecord.reconciliation, func.count()).group_by(
                KbDeltaRecord.dataset, KbDeltaRecord.reconciliation
            )
        ).all()
    )
    rep["embedding_configs"] = [
        {"key": c.config_key, "revision": c.revision, "dimensions": c.dimensions, "weights_sha256": c.weights_sha256}
        for c in db.execute(select(KbEmbeddingConfig)).scalars()
    ]
    return rep
