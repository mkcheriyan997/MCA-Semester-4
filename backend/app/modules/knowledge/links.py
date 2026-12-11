"""Link imported requirements to ingested source text by their stated location (deterministic).

The RTM statement is a PARAPHRASE, so no link claims that the statement's wording occurs in the
source. A link only records whether the stated clause marker (e.g. ``4.6.3``, ``Box 4.2``) is
present at the stated PDF page, and which passage holds it.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.models import (
    KbDocument,
    KbDocumentVersion,
    KbExtractionRun,
    KbImport,
    KbPassage,
    KbRequirement,
    KbRequirementLink,
    KbUnit,
)

LINKER_VERSION = "req-link-1"
_NUM = re.compile(r"§\s*(\d{1,2}(?:\.\d{1,2}){0,3})")
_BOXTAB = re.compile(r"\b(Box|Table)\s+(\d{1,2}\.\d{1,2})\b")


def parse_pages(text: str | None) -> list[int]:
    if not text:
        return []
    m = re.match(r"\s*(\d{1,4})\s*(?:[-–]\s*(\d{1,4}))?", text)
    if not m:
        return []
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    if b < a or b - a > 20:
        return [a]
    return list(range(a, b + 1))


def parse_markers(clause_ref: str | None) -> list[tuple[str, str]]:
    """-> [(passage clause_ref, line-start regex)] most specific first."""
    if not clause_ref:
        return []
    out: list[tuple[str, str]] = []
    for kind, num in _BOXTAB.findall(clause_ref):
        out.append((f"{kind} {num}", rf"(?m)^\s*{kind}\s+{re.escape(num)}\b"))
    for num in _NUM.findall(clause_ref):
        if "." in num:
            out.append((num, rf"(?m)^\s*{re.escape(num)}\s"))
    return out


def current_runs(db: Session) -> dict[uuid.UUID, tuple[KbDocumentVersion, KbExtractionRun]]:
    """source_id -> (current PDF version, its latest succeeded run) for ingested sources."""
    rows = db.execute(
        select(KbDocument.source_id, KbDocumentVersion, KbExtractionRun)
        .join(KbDocumentVersion, KbDocumentVersion.document_id == KbDocument.id)
        .join(KbExtractionRun, KbExtractionRun.version_id == KbDocumentVersion.id)
        .where(
            KbDocumentVersion.lifecycle_status == "current",
            KbExtractionRun.status == "succeeded",
            KbDocumentVersion.media_type == "application/pdf",
        )
        .order_by(KbExtractionRun.finished_at)
    ).all()
    out: dict = {}
    for sid, v, r in rows:
        out[sid] = (v, r)  # latest wins
    return out


def link_requirements(db: Session) -> dict:
    imp = (
        db.execute(select(KbImport).where(KbImport.dataset == "RTM").order_by(KbImport.imported_at.desc()))
        .scalars()
        .first()
    )
    if imp is None:
        return {"error": "no RTM import"}
    runs = current_runs(db)
    counts: dict[str, int] = {}
    existing = {
        r
        for (r,) in db.execute(
            select(KbRequirementLink.requirement_id).where(KbRequirementLink.linker_version == LINKER_VERSION)
        )
    }
    unit_cache: dict[uuid.UUID, dict[int, KbUnit]] = {}
    reqs = db.execute(
        select(KbRequirement).where(KbRequirement.import_id == imp.id).order_by(KbRequirement.row_number)
    ).scalars()
    created = 0
    for q in reqs:
        if q.id in existing:
            continue
        status, version_id, passage_id, detail = _link_one(db, q, runs, unit_cache)
        db.add(
            KbRequirementLink(
                requirement_id=q.id,
                version_id=version_id,
                passage_id=passage_id,
                status=status,
                linker_version=LINKER_VERSION,
                detail=detail,
            )
        )
        counts[status] = counts.get(status, 0) + 1
        created += 1
    db.flush()
    return {"created": created, "by_status": dict(sorted(counts.items())), "linker_version": LINKER_VERSION}


def _link_one(db, q: KbRequirement, runs, unit_cache):
    if q.source_id is None or q.source_id not in runs:
        return "source_not_ingested", None, None, {"source_resolution": q.source_resolution}
    v, run = runs[q.source_id]
    pages = parse_pages(q.pdf_page)
    if not pages:
        return "no_location", v.id, None, {"pdf_page_text": q.pdf_page}
    units = unit_cache.get(run.id)
    if units is None:
        units = {
            u.pdf_page: u
            for u in db.execute(select(KbUnit).where(KbUnit.run_id == run.id, KbUnit.unit_type == "pdf_page")).scalars()
        }
        unit_cache[run.id] = units
    texts = {p: units[p] for p in pages if p in units and units[p].raw_text.strip()}
    if not texts:
        reason = "page_out_of_range" if not any(p in units for p in pages) else "page_has_no_text_layer"
        return "not_located", v.id, None, {"pages": pages, "reason": reason}
    markers = parse_markers(q.clause_ref)
    for ref, rx in markers:
        for p, u in texts.items():
            if re.search(rx, u.raw_text):
                pas = (
                    db.execute(
                        select(KbPassage).where(
                            KbPassage.run_id == run.id,
                            KbPassage.clause_ref == ref,
                            KbPassage.parent_id.is_(None),
                            KbPassage.pdf_page_start <= p,
                            KbPassage.pdf_page_end >= p,
                        )
                    )
                    .scalars()
                    .first()
                )
                if pas is not None:
                    return (
                        "clause_located",
                        v.id,
                        pas.id,
                        {
                            "page": p,
                            "marker": ref,
                            "printed_page": u.printed_page,
                            "stated_printed_page": q.printed_page,
                        },
                    )
                return "page_only", v.id, None, {"page": p, "marker": ref, "reason": "marker_found_no_matching_passage"}
    return (
        "page_only",
        v.id,
        None,
        {
            "pages": pages,
            "markers": [m for m, _ in markers],
            "reason": "marker_not_found_on_stated_page" if markers else "no_clause_marker",
        },
    )
