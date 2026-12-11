"""Candidate retrieval over the knowledge base: BM25, exact-vector cosine, and RRF hybrid.

Access control comes FIRST: every query is restricted (in SQL, under RLS) to globally available
official content plus the institution-specific content of institutions the caller may read. BM25
statistics, vector candidates, counts and caches are all computed over that visible corpus only.

Retrieval returns CANDIDATE passages. It does not decide applicability, interpret a provision or
answer a question; scores are ranking signals, never probabilities of ethical correctness.
Exact references (clause numbers, Box/Table labels, requirement IDs) are resolved separately and
reported as ``exact_matches`` - independent of ranking.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.ai.embeddings import EmbeddingProvider, EmbeddingUnavailable
from app.modules.knowledge import bm25
from app.modules.knowledge.models import (
    KbDocument,
    KbDocumentVersion,
    KbEmbedding,
    KbEmbeddingConfig,
    KbExtractionRun,
    KbPassage,
    KbRequirement,
    KbRequirementLink,
    KbSource,
)

MODES = ("keyword", "semantic", "hybrid")
SCORE_NOTE = "Ranking signals only - not a probability that a provision applies or that any conclusion is correct."


@dataclass(frozen=True)
class Scope:
    """What the caller may see. ``institutions`` = institution-specific content readable by the caller."""

    global_content: bool
    institutions: frozenset[uuid.UUID] = frozenset()

    def key(self) -> tuple:
        return (self.global_content, tuple(sorted(str(i) for i in self.institutions)))


@dataclass(frozen=True)
class Filters:
    source_keys: tuple[str, ...] = ()
    document_keys: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    lifecycle: tuple[str, ...] = ("current",)
    authority_classes: tuple[str, ...] = ()
    include_institution_content: bool = True

    def key(self) -> tuple:
        return (
            self.source_keys,
            self.document_keys,
            self.kinds,
            self.lifecycle,
            self.authority_classes,
            self.include_institution_content,
        )


class RetrievalUnavailable(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class SearchResult:
    mode: str
    query: str
    items: list[dict]
    exact_matches: list[dict]
    evidence_state: str
    visible_passages: int
    timings_ms: dict
    notes: list[str] = field(default_factory=list)


def _visible(stmt: Select, scope: Scope, filters: Filters) -> Select:
    conds = []
    if scope.global_content:
        conds.append(KbPassage.institution_id.is_(None))
    if filters.include_institution_content and scope.institutions:
        conds.append(KbPassage.institution_id.in_(list(scope.institutions)))
    if not conds:
        return stmt.where(False)
    stmt = stmt.where(or_(*conds))
    stmt = stmt.join(KbDocumentVersion, KbDocumentVersion.id == KbPassage.version_id).where(
        KbDocumentVersion.lifecycle_status.in_(list(filters.lifecycle))
    )
    # only the latest successful extraction run of each version is searchable
    latest_run = aliased(KbExtractionRun)
    latest = (
        select(func.max(latest_run.finished_at))
        .where(latest_run.version_id == KbPassage.version_id, latest_run.status == "succeeded")
        .correlate(KbPassage)
        .scalar_subquery()
    )
    stmt = stmt.join(KbExtractionRun, KbExtractionRun.id == KbPassage.run_id).where(
        KbExtractionRun.finished_at == latest
    )
    if filters.source_keys or filters.authority_classes:
        stmt = stmt.join(KbSource, KbSource.id == KbPassage.source_id)
        if filters.source_keys:
            stmt = stmt.where(KbSource.source_key.in_(list(filters.source_keys)))
        if filters.authority_classes:
            stmt = stmt.where(KbSource.authority_class.in_(list(filters.authority_classes)))
    if filters.document_keys:
        stmt = stmt.join(KbDocument, KbDocument.id == KbPassage.document_id).where(
            KbDocument.document_key.in_(list(filters.document_keys))
        )
    if filters.kinds:
        stmt = stmt.where(KbPassage.kind.in_(list(filters.kinds)))
    return stmt.where(KbPassage.embed.is_(True))


# ------------------------------------------------------------------------ BM25 index cache


class _IndexCache:
    """Small LRU of BM25 indexes. The key includes the caller's exact visibility scope and
    filters, so an index built for one institution can never serve another."""

    def __init__(self, size: int = 16):
        self.size = size
        self._d: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            v = self._d.get(key)
            if v is not None:
                self._d.move_to_end(key)
            return v

    def put(self, key, value):
        with self._lock:
            self._d[key] = value
            self._d.move_to_end(key)
            while len(self._d) > self.size:
                self._d.popitem(last=False)

    def clear(self):
        with self._lock:
            self._d.clear()


INDEX_CACHE = _IndexCache()


def _fingerprint(db: Session, scope: Scope, filters: Filters) -> tuple:
    stmt = _visible(
        select(func.count(KbPassage.id), func.max(KbExtractionRun.finished_at)).select_from(KbPassage), scope, filters
    )
    n, last = db.execute(stmt).one()
    return (n, str(last))


def keyword_index(db: Session, scope: Scope, filters: Filters) -> tuple[bm25.BM25Index, int]:
    fp = _fingerprint(db, scope, filters)
    key = (scope.key(), filters.key(), fp)
    idx = INDEX_CACHE.get(key)
    if idx is None:
        rows = db.execute(
            _visible(
                select(
                    KbPassage.id,
                    KbPassage.bm25_tf,
                    KbPassage.bm25_len,
                    KbPassage.version_id,
                    KbPassage.seq,
                    KbPassage.passage_uid,
                ).select_from(KbPassage),
                scope,
                filters,
            )
        ).all()
        idx = bm25.BM25Index(
            bm25.Doc(key=r.id, order=(str(r.version_id), r.seq, r.passage_uid), tf=r.bm25_tf, length=r.bm25_len)
            for r in rows
        )
        INDEX_CACHE.put(key, idx)
    return idx, fp[0]


def keyword_ranking(
    db: Session, query: str, scope: Scope, filters: Filters, k: int
) -> tuple[list[tuple[uuid.UUID, float]], int]:
    idx, n = keyword_index(db, scope, filters)
    return [(d.key, s) for d, s in idx.search(query, k)], n


def semantic_ranking(
    db: Session, provider: EmbeddingProvider, query: str, scope: Scope, filters: Filters, k: int
) -> list[tuple[uuid.UUID, float]]:
    cfg = db.execute(
        select(KbEmbeddingConfig).where(KbEmbeddingConfig.config_key == provider.spec.config_key)
    ).scalar_one_or_none()
    if cfg is None:
        raise RetrievalUnavailable("embedding_index_missing", "No embeddings exist for the configured model.")
    qv = provider.embed_query(query)
    dist = KbEmbedding.embedding.cosine_distance(qv)
    stmt = (
        _visible(
            select(KbPassage.id, dist.label("d"))
            .select_from(KbPassage)
            .join(KbEmbedding, and_(KbEmbedding.passage_id == KbPassage.id, KbEmbedding.config_id == cfg.id)),
            scope,
            filters,
        )
        .order_by(dist, KbPassage.passage_uid)
        .limit(k)
    )
    return [(r.id, 1.0 - float(r.d)) for r in db.execute(stmt).all()]


# ------------------------------------------------------------------------- exact references

_REQ = re.compile(r"\b(FR-[A-Z]{2,4}-\d{2}(?:-R\d)?|[A-Z]{2,4}[0-9]?-\d{3}(?:\.\d{1,2})?)\b")
_CLAUSE = re.compile(r"(?:§\s*|\b(?:clause|section|para(?:graph)?)\s+)?\b(\d{1,2}(?:\.\d{1,2}){1,3})\b", re.I)
_BOXTAB = re.compile(r"\b(box|table)\s+(\d{1,2}\.\d{1,2})\b", re.I)


def exact_references(
    db: Session, query: str, scope: Scope, filters: Filters, *, include_requirements: bool = True
) -> list[dict]:
    out: list[dict] = []
    refs = [f"{m.group(1).title()} {m.group(2)}" for m in _BOXTAB.finditer(query)]
    stripped = _BOXTAB.sub(" ", query)
    refs += [m.group(1) for m in _CLAUSE.finditer(stripped)]
    seen: set = set()
    for ref in refs:
        rows = db.execute(
            _visible(select(KbPassage.id).select_from(KbPassage), scope, filters)
            .where(KbPassage.clause_ref == ref)
            .order_by(KbPassage.passage_uid)
            .limit(5)
        ).all()
        for (pid,) in rows:
            if pid not in seen:
                seen.add(pid)
                out.append({"match": "clause_ref", "reference": ref, "passage_id": pid})
    for m in _REQ.finditer(query.upper()) if include_requirements else ():
        rid = m.group(1)
        req = (
            db.execute(select(KbRequirement).where(KbRequirement.req_id == rid).order_by(KbRequirement.row_number))
            .scalars()
            .first()
        )
        if req is None:
            out.append({"match": "requirement_id", "reference": rid, "requirement_found": False})
            continue
        link = db.execute(select(KbRequirementLink).where(KbRequirementLink.requirement_id == req.id)).scalars().first()
        entry = {
            "match": "requirement_id",
            "reference": rid,
            "requirement_found": True,
            "link_status": link.status if link else None,
            "requirement_id": req.id,
        }
        if link and link.passage_id:
            vis = db.execute(
                _visible(
                    select(KbPassage.id).select_from(KbPassage), scope, Filters(lifecycle=filters.lifecycle)
                ).where(KbPassage.id == link.passage_id)
            ).first()
            if vis:
                entry["passage_id"] = link.passage_id
        out.append(entry)
    return out


# ------------------------------------------------------------------------------- hydration


def hydrate(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    if not ids:
        return {}
    rows = db.execute(
        select(KbPassage, KbDocumentVersion, KbDocument, KbSource)
        .join(KbDocumentVersion, KbDocumentVersion.id == KbPassage.version_id)
        .join(KbDocument, KbDocument.id == KbPassage.document_id)
        .join(KbSource, KbSource.id == KbPassage.source_id)
        .where(KbPassage.id.in_(ids))
    ).all()
    out = {}
    for p, v, d, s in rows:
        out[p.id] = passage_view(p, v, d, s)
    return out


def passage_view(p: KbPassage, v: KbDocumentVersion, d: KbDocument, s: KbSource) -> dict:
    return {
        "passage_id": str(p.id),
        "passage_uid": p.passage_uid,
        "text": p.passage_text,
        "text_kind": "official_source_text",
        "content_trust": "untrusted_document_text",
        "text_sha256": p.text_sha256,
        "context": p.context,
        "kind": p.kind,
        "clause_ref": p.clause_ref,
        "heading": p.heading,
        "section_path": p.section_path,
        "parent_passage_id": str(p.parent_id) if p.parent_id else None,
        "part_index": p.part_index,
        "reference_markers": p.reference_markers,
        "needs_manual_verification": p.needs_manual_verification,
        "verification_reasons": p.verification_reasons,
        "location": {
            "document_key": d.document_key,
            "document_title": d.title,
            "version_id": str(v.id),
            "version_label": v.version_label,
            "version_sha256": v.sha256,
            "lifecycle_status": v.lifecycle_status,
            "pdf_page_start": p.pdf_page_start,
            "pdf_page_end": p.pdf_page_end,
            "printed_page_start": p.printed_page_start,
            "printed_page_end": p.printed_page_end,
            "docx_location": p.docx_location,
            "segments": p.segments,
        },
        "source": {
            "source_id": str(s.id),
            "source_key": s.source_key,
            "register_id": s.register_id,
            "title": s.title,
            "authority_class": s.authority_class,
            "authority_text": s.authority_text,
            "baseline_status": s.baseline_status,
            "activation_status": s.activation_status,
            "institution_specific": s.institution_id is not None,
        },
        "is_active_rule": False,
    }


# ---------------------------------------------------------------------------------- search


def search(
    db: Session,
    query: str,
    *,
    mode: str,
    scope: Scope,
    filters: Filters,
    limit: int,
    candidate_k: int,
    rrf_k: int,
    provider: EmbeddingProvider | None,
    weak_similarity: float = 0.60,
    include_requirements: bool = True,
) -> SearchResult:
    if mode not in MODES:
        raise ValueError("mode must be keyword, semantic or hybrid")
    query = query.strip()
    if not query:
        raise ValueError("empty query")
    t0 = time.perf_counter()
    timings: dict = {}
    notes: list[str] = []
    kw: list[tuple[uuid.UUID, float]] = []
    sem: list[tuple[uuid.UUID, float]] = []
    visible = 0
    if mode in ("keyword", "hybrid"):
        t = time.perf_counter()
        kw, visible = keyword_ranking(db, query, scope, filters, candidate_k)
        timings["keyword"] = round((time.perf_counter() - t) * 1000, 2)
    if mode in ("semantic", "hybrid"):
        if provider is None:
            raise RetrievalUnavailable("embedding_unavailable", "Semantic retrieval is unavailable.")
        t = time.perf_counter()
        try:
            sem = semantic_ranking(db, provider, query, scope, filters, candidate_k)
        except EmbeddingUnavailable as exc:
            raise RetrievalUnavailable("embedding_unavailable", "Semantic retrieval is unavailable.") from exc
        timings["semantic"] = round((time.perf_counter() - t) * 1000, 2)
        if not visible:
            visible = db.execute(
                _visible(select(func.count(KbPassage.id)).select_from(KbPassage), scope, filters)
            ).scalar_one()
    kw_rank = {pid: i + 1 for i, (pid, _) in enumerate(kw)}
    sem_rank = {pid: i + 1 for i, (pid, _) in enumerate(sem)}
    kw_score = dict(kw)
    sem_score = dict(sem)
    if mode == "keyword":
        ranked = [(pid, None) for pid, _ in kw]
    elif mode == "semantic":
        ranked = [(pid, None) for pid, _ in sem]
    else:
        fused = bm25.reciprocal_rank_fusion([[p for p, _ in kw], [p for p, _ in sem]], k=rrf_k)
        ranked = [(pid, score) for pid, score, _ in fused]
    t = time.perf_counter()
    views = hydrate(db, [pid for pid, _ in ranked[: limit * 3]])
    items: list[dict] = []
    by_text: dict[str, dict] = {}
    for pid, rrf in ranked:
        v = views.get(pid)
        if v is None:
            continue
        dup = by_text.get(v["text_sha256"])
        if dup is not None:  # identical text in another document (e.g. PDF and DOCX of one form)
            dup.setdefault("duplicates", []).append(
                {"passage_id": v["passage_id"], "document_key": v["location"]["document_key"]}
            )
            continue
        v["retrieval"] = {
            "mode": mode,
            "rank": len(items) + 1,
            "keyword_rank": kw_rank.get(pid),
            "semantic_rank": sem_rank.get(pid),
            "bm25_score": round(kw_score[pid], 4) if pid in kw_score else None,
            "cosine_similarity": round(sem_score[pid], 4) if pid in sem_score else None,
            "rrf_score": round(rrf, 6) if rrf is not None else None,
        }
        by_text[v["text_sha256"]] = v
        items.append(v)
        if len(items) >= limit:
            break
    timings["hydrate"] = round((time.perf_counter() - t) * 1000, 2)
    exact = exact_references(db, query, scope, filters, include_requirements=include_requirements)
    ex_views = hydrate(db, [e["passage_id"] for e in exact if e.get("passage_id")])
    for e in exact:
        if e.get("passage_id"):
            e["passage"] = ex_views.get(e["passage_id"])
            e["passage_id"] = str(e["passage_id"])
        if e.get("requirement_id"):
            e["requirement_id"] = str(e["requirement_id"])
    if not items and not any(e.get("passage") for e in exact):
        state = "no_candidates"
    else:
        best_sem = max((x for _, x in sem), default=None)
        strong_kw = any(len(set(bm25.tokenize(query)) & set(_terms(views.get(pid)))) >= 2 for pid, _ in kw[:5])
        if any(e.get("passage") for e in exact):
            state = "candidates"
        elif mode == "keyword":
            state = "candidates" if strong_kw else "weak_candidates"
        elif best_sem is not None and best_sem < weak_similarity and not strong_kw:
            state = "weak_candidates"
        else:
            state = "candidates"
    if state != "candidates":
        notes.append(
            "Insufficient evidence: no passage strongly matches this query. Do not treat these results as an answer."
        )
    timings["total"] = round((time.perf_counter() - t0) * 1000, 2)
    return SearchResult(mode, query, items, exact, state, visible, timings, notes)


def _terms(view: dict | None) -> list[str]:
    if not view:
        return []
    return bm25.tokenize(view["text"])


# ---------------------------------------------------------------- HEGEA preparation interface


def linked_evidence_for_requirements(db: Session, req_ids: list[str], scope: Scope) -> list[dict]:
    """Mandatory / explicitly linked requirements -> their located passages, INDEPENDENT of any
    retrieval ranking (for later HEGEA use). Returns link status for each requirement so callers
    can see what is located, page-only, not located or not ingested."""
    out = []
    for rid in req_ids:
        req = (
            db.execute(select(KbRequirement).where(KbRequirement.req_id == rid).order_by(KbRequirement.row_number))
            .scalars()
            .first()
        )
        if req is None:
            out.append({"req_id": rid, "found": False})
            continue
        link = db.execute(select(KbRequirementLink).where(KbRequirementLink.requirement_id == req.id)).scalars().first()
        entry = {
            "req_id": rid,
            "found": True,
            "record_kind": req.record_kind,
            "obligation_type": req.obligation_type,
            "link_status": link.status if link else None,
            "passage": None,
        }
        if link and link.passage_id:
            row = db.execute(
                _visible(select(KbPassage.id).select_from(KbPassage), scope, Filters()).where(
                    KbPassage.id == link.passage_id
                )
            ).first()
            if row:
                entry["passage"] = hydrate(db, [link.passage_id]).get(link.passage_id)
        out.append(entry)
    return out
