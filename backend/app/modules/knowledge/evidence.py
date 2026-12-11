"""Evidence verification infrastructure (FR-AIA-05-R1 stages (i) and (ii); F5 adds (iii) and (iv)).

Given a citation (a passage, optionally a quoted span and a claimed location) this module checks,
deterministically and without any model:

* integrity      - the stored passage text is re-derived from the stored raw extraction units
                   (``segments``) and re-hashed; it must equal ``text_sha256``.
* fidelity       - the quote occurs in the passage: ``exact`` (byte-for-byte), ``normalised``
                   (equal after textnorm: whitespace, quotes, dashes, soft hyphens, line-break
                   hyphenation - case is kept) or ``not_found``.
* citation validity - ``current`` / ``superseded`` / ``draft`` / ``unverified`` (lifecycle of the
                   cited version) or ``missing`` (the citation resolves to nothing visible).
* location       - a claimed PDF page / printed page / clause reference is compared with the
                   location of the matched span (not merely the passage's range).

Fidelity and validity are reported SEPARATELY. The overall ``evidence_check`` is exactly
"Evidence verified" or "Failed (<reason>)". It never marks a FINDING verified: per FR-AIA-05-R1,
passing fidelity alone never makes a finding verified, so ``interpretation`` and ``applicability``
are always "not verified (F5)" here and the finding status says reviewer confirmation is required.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge import chunking
from app.modules.knowledge.models import KbDocument, KbDocumentVersion, KbExtractionRun, KbPassage, KbSource, KbUnit
from app.modules.knowledge.textnorm import normalize

VERIFIER_VERSION = "evidence-verify-1"
EVIDENCE_VERIFIED = "Evidence verified"
NOT_VERIFIED_F5 = "not verified (F5)"
FINDING_STATUS = (
    "Not a verified finding - interpretation and applicability require F5 checks and reviewer confirmation."
)
MAX_QUOTE_CHARS = 4000
_VALIDITY = {
    "current": "current",
    "superseded": "superseded",
    "historical": "superseded",
    "draft": "draft",
    "unverified": "unverified",
}


@dataclass(frozen=True)
class Citation:
    passage_id: uuid.UUID | None = None
    passage_uid: str | None = None
    quote: str | None = None
    pdf_page: int | None = None
    printed_page: str | None = None
    clause_ref: str | None = None


def failed(reason: str) -> str:
    return f"Failed ({reason})"


def _resolve(db: Session, c: Citation) -> KbPassage | None:
    # RLS: a passage of an institution the caller cannot read is invisible and resolves to nothing
    if c.passage_id is not None:
        return db.get(KbPassage, c.passage_id)
    if c.passage_uid:
        return db.execute(select(KbPassage).where(KbPassage.passage_uid == c.passage_uid)).scalar_one_or_none()
    return None


def rederive_text(db: Session, p: KbPassage) -> str | None:
    """Re-build the passage text from the stored raw units; None if a referenced unit is gone."""
    seqs = sorted({int(s[0]) for s in p.segments})
    rows = db.execute(select(KbUnit.seq, KbUnit.raw_text).where(KbUnit.run_id == p.run_id, KbUnit.seq.in_(seqs))).all()
    raw = {r.seq: r.raw_text for r in rows}
    if set(raw) != set(seqs):
        return None
    return chunking.text_from_segments(raw, p.segments)


def _segment_starts(p: KbPassage) -> list[tuple[int, int, int, int]]:
    """(passage_offset_start, passage_offset_end, unit_seq, unit_offset_start) for each segment."""
    out, pos = [], 0
    for u, s, e in p.segments:
        out.append((pos, pos + (e - s), int(u), int(s)))
        pos += (e - s) + 1  # joined by one newline
    return out


def find_quote(passage_text: str, quote: str) -> tuple[str, tuple[int, int] | None]:
    """Return (fidelity, passage-raw span)."""
    i = passage_text.find(quote)
    if i >= 0:
        return "exact", (i, i + len(quote))
    np_, nq = normalize(passage_text), normalize(quote)
    if not nq.text:
        return "not_found", None
    j = np_.text.find(nq.text)
    if j >= 0:
        return "normalised", np_.raw_span(j, j + len(nq.text))
    return "not_found", None


def _span_units(db: Session, p: KbPassage, span: tuple[int, int]) -> list[KbUnit]:
    seqs = [u for (a, b, u, _) in _segment_starts(p) if a < span[1] and span[0] < b]
    if not seqs:
        return []
    return list(
        db.execute(select(KbUnit).where(KbUnit.run_id == p.run_id, KbUnit.seq.in_(seqs)).order_by(KbUnit.seq)).scalars()
    )


def verify(db: Session, c: Citation) -> dict:
    out: dict = {
        "verifier_version": VERIFIER_VERSION,
        "citation_validity": "missing",
        "fidelity": "not_checked",
        "integrity": "not_checked",
        "location": {"status": "not_claimed"},
        "interpretation": NOT_VERIFIED_F5,
        "applicability": NOT_VERIFIED_F5,
        "finding_status": FINDING_STATUS,
        "is_active_rule": False,
    }
    if c.quote is not None and len(c.quote) > MAX_QUOTE_CHARS:
        out["evidence_check"] = failed("quote too long")
        return out
    p = _resolve(db, c)
    if p is None:
        out["evidence_check"] = failed("citation not found")
        return out
    v = db.get(KbDocumentVersion, p.version_id)
    d = db.get(KbDocument, p.document_id)
    s = db.get(KbSource, p.source_id)
    run = db.get(KbExtractionRun, p.run_id)
    out["passage"] = {
        "passage_id": str(p.id),
        "passage_uid": p.passage_uid,
        "clause_ref": p.clause_ref,
        "kind": p.kind,
        "document_key": d.document_key,
        "version_id": str(v.id),
        "version_label": v.version_label,
        "version_sha256": v.sha256,
        "lifecycle_status": v.lifecycle_status,
        "source_key": s.source_key,
        "register_id": s.register_id,
        "pdf_page_start": p.pdf_page_start,
        "pdf_page_end": p.pdf_page_end,
        "printed_page_start": p.printed_page_start,
        "printed_page_end": p.printed_page_end,
        "docx_location": p.docx_location,
        "needs_manual_verification": p.needs_manual_verification,
        "verification_reasons": p.verification_reasons,
    }
    out["citation_validity"] = _VALIDITY.get(v.lifecycle_status, "unverified")
    # a passage from a superseded extraction run is not the current reading of the version
    newer = (
        db.execute(
            select(KbExtractionRun.id).where(
                KbExtractionRun.version_id == v.id,
                KbExtractionRun.status == "succeeded",
                KbExtractionRun.finished_at > run.finished_at,
            )
        ).first()
        if run is not None and run.finished_at is not None
        else None
    )
    out["extraction_run"] = {
        "run_id": str(p.run_id),
        "latest": newer is None,
        "extractor_version": run.extractor_version if run else None,
    }

    derived = rederive_text(db, p)
    if derived is None:
        out["integrity"] = "units_missing"
    elif derived != p.passage_text or chunking.sha256_text(derived) != p.text_sha256:
        out["integrity"] = "checksum_mismatch"
    else:
        out["integrity"] = "ok"

    span = None
    if c.quote is not None:
        if not c.quote.strip():
            out["fidelity"] = "not_found"
        else:
            out["fidelity"], span = find_quote(p.passage_text, c.quote)
        if span is not None:
            out["match"] = {"passage_offsets": list(span), "matched_text": p.passage_text[span[0] : span[1]]}

    claimed = c.pdf_page is not None or c.printed_page is not None or c.clause_ref is not None
    if claimed:
        units = _span_units(db, p, span) if span is not None else []
        pdf_pages = sorted({u.pdf_page for u in units if u.pdf_page is not None}) or [
            x for x in range(p.pdf_page_start or 0, (p.pdf_page_end or -1) + 1)
        ]
        printed = sorted({u.printed_page for u in units if u.printed_page}) or [
            x for x in (p.printed_page_start, p.printed_page_end) if x
        ]
        problems = []
        if c.pdf_page is not None and c.pdf_page not in pdf_pages:
            problems.append("pdf_page")
        if c.printed_page is not None and c.printed_page.strip() not in printed:
            problems.append("printed_page")
        if c.clause_ref is not None and (p.clause_ref or "").strip() != c.clause_ref.strip():
            problems.append("clause_ref")
        out["location"] = {
            "status": "valid" if not problems else "mismatch",
            "mismatched": problems,
            "actual": {"pdf_pages": pdf_pages, "printed_pages": printed, "clause_ref": p.clause_ref},
        }

    out["evidence_check"] = _overall(out, quote_given=c.quote is not None)
    return out


def _overall(out: dict, *, quote_given: bool) -> str:
    if out["integrity"] == "checksum_mismatch":
        return failed("stored text does not match its checksum")
    if out["integrity"] == "units_missing":
        return failed("source extraction units missing")
    if not quote_given:
        return failed("no quoted span supplied")
    if out["fidelity"] == "not_found":
        return failed("quote not found at the cited passage")
    if out["location"]["status"] == "mismatch":
        return failed("stated location does not match: " + ", ".join(out["location"]["mismatched"]))
    if out["citation_validity"] != "current":
        return failed(f"citation is {out['citation_validity']}")
    if not out["extraction_run"]["latest"]:
        return failed("cited passage belongs to a superseded extraction run")
    return EVIDENCE_VERIFIED
