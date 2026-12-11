"""F3 retrieval-development benchmark evaluator (reproducible; read-only against the database).

Run from backend/ with the project venv:
    .venv/bin/python ../benchmarks/retrieval/evaluate.py --out ../docs/internal/evidence/F3/benchmark.json

It uses the same search and evidence functions as the API, through the least-privileged runtime role
under RLS (a synthetic session context with global-content visibility only). Nothing is written to
the database. Metrics are computed only from what is actually retrieved; no number is estimated.

Metrics (answerable questions, top-k of the deduplicated result list):
  hit@k     any expected passage group retrieved in the top k
  recall@k  fraction of the question's expected groups retrieved in the top k
  MRR       1 / rank of the first relevant result (0 if none in the top 10)
  nDCG@10   binary gain, one per expected group (first hit only), ideal = min(groups, 10)
Insufficient-evidence behaviour: for no-evidence / coverage-gap questions the correct outcome is an
evidence_state other than "candidates"; for answerable questions it is "candidates".
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import resource
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.ai.embeddings import get_embedding_provider  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import get_engine  # noqa: E402
from app.db.session import TenantContext, session_factory, set_tenant_context  # noqa: E402
from app.modules.knowledge import evidence  # noqa: E402
from app.modules.knowledge import search as kbsearch  # noqa: E402
from app.modules.knowledge.models import (  # noqa: E402
    KbDocument,
    KbDocumentVersion,
    KbEmbedding,
    KbExtractionRun,
    KbPassage,
)
from app.modules.knowledge.textnorm import normalize  # noqa: E402

MODES = ("keyword", "semantic", "hybrid")
KS = (1, 3, 5, 10)
THRESHOLDS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.72, 0.75, 0.78, 0.80)


def rss_mb() -> float:
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return float("nan")


def peak_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    i = min(len(xs) - 1, max(0, math.ceil(p / 100 * len(xs)) - 1))
    return round(xs[i], 2)


def resolve(db, exp: dict) -> list[KbPassage]:
    """Embeddable passages of the latest successful run of the current version whose normalised
    text contains the normalised quote (and match clause_ref when given)."""
    stmt = (
        select(KbPassage)
        .join(KbDocument, KbDocument.id == KbPassage.document_id)
        .join(KbDocumentVersion, KbDocumentVersion.id == KbPassage.version_id)
        .where(
            KbDocument.document_key == exp["document_key"],
            KbDocumentVersion.lifecycle_status == "current",
            KbPassage.embed.is_(True),
        )
    )
    if exp.get("clause_ref"):
        stmt = stmt.where(KbPassage.clause_ref == exp["clause_ref"])
    rows = db.execute(stmt).scalars().all()
    latest = {}
    for p in rows:
        r = db.get(KbExtractionRun, p.run_id)
        latest.setdefault(p.version_id, set()).add((r.finished_at, r.id))
    keep = {vid: max(v)[1] for vid, v in latest.items()}
    q = normalize(exp["quote"]).text
    return [p for p in rows if p.run_id == keep[p.version_id] and q in normalize(p.passage_text).text]


def item_ids(item: dict) -> set[str]:
    return {item["passage_id"], *(d["passage_id"] for d in item.get("duplicates", []))}


def score_question(items: list[dict], groups: list[set[str]]) -> dict:
    first_rank = None
    found_at: dict[int, int] = {}
    dcg = 0.0
    for rank, it in enumerate(items[:10], start=1):
        ids = item_ids(it)
        hit_groups = [gi for gi, g in enumerate(groups) if ids & g and gi not in found_at]
        if any(ids & g for g in groups) and first_rank is None:
            first_rank = rank
        for gi in hit_groups:
            found_at[gi] = rank
            dcg += 1 / math.log2(rank + 1)
    ideal = sum(1 / math.log2(r + 1) for r in range(1, min(len(groups), 10) + 1))
    out = {
        "first_relevant_rank": first_rank,
        "mrr": (1 / first_rank) if first_rank else 0.0,
        "ndcg@10": dcg / ideal if ideal else 0.0,
    }
    for k in KS:
        out[f"hit@{k}"] = 1.0 if first_rank and first_rank <= k else 0.0
        out[f"recall@{k}"] = sum(1 for r in found_at.values() if r <= k) / len(groups)
    return out


def mean(rows, key):
    vals = [r[key] for r in rows]
    return round(sum(vals) / len(vals), 4) if vals else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    fixture = json.loads((HERE / "questions.json").read_text())
    qs = fixture["questions"]
    s = get_settings()
    report: dict = {
        "benchmark": fixture["benchmark"],
        "fixture_version": fixture["version"],
        "nature": fixture["nature"],
        "machine": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "cpus": os.cpu_count(),
            "embedding_threads": s.embedding_threads,
        },
        "config": {
            "rrf_k": s.kb_rrf_k,
            "candidate_k": s.kb_candidate_k,
            "result_limit": 10,
            "weak_similarity_configured": s.kb_weak_similarity,
            "vector_search": "exact (sequential scan, cosine)",
        },
        "memory_mb": {"rss_start": round(rss_mb(), 1)},
    }
    sf = session_factory(get_engine())  # runtime role, RLS applies
    db = sf()
    set_tenant_context(db, TenantContext(user_id=uuid.uuid4()))  # global content only, no institution
    scope, filters = kbsearch.Scope(global_content=True), kbsearch.Filters()

    # --- resolve expected passages -------------------------------------------------------------------
    resolution, problems = {}, []
    for q in qs:
        groups = []
        for exp in q["expected"]:
            ps = resolve(db, exp)
            if not ps:
                problems.append(f"{q['id']}: quote not resolved in {exp['document_key']} {exp.get('clause_ref')}")
            groups.append(ps)
        resolution[q["id"]] = groups
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 2
    report["expected_passages"] = {
        qid: [
            [
                {
                    "passage_uid": p.passage_uid,
                    "clause_ref": p.clause_ref,
                    "pdf_page": p.pdf_page_start,
                    "printed_page": p.printed_page_start,
                    "docx_location": p.docx_location,
                }
                for p in g
            ]
            for g in groups
        ]
        for qid, groups in resolution.items()
    }

    # --- provider and cold starts ---------------------------------------------------------------------------
    provider = get_embedding_provider(s)
    t = time.perf_counter()
    provider.embed_query("warm-up query")
    report["cold_start_ms"] = {"embedding_model_load_and_first_query": round((time.perf_counter() - t) * 1000, 1)}
    report["memory_mb"]["rss_after_model_load"] = round(rss_mb(), 1)
    kbsearch.INDEX_CACHE.clear()
    t = time.perf_counter()
    kbsearch.keyword_index(db, scope, filters)
    report["cold_start_ms"]["bm25_index_build"] = round((time.perf_counter() - t) * 1000, 1)

    # --- retrieval quality and latency -----------------------------------------------------------------------
    per_q: dict = {}
    lat: dict = {m: [] for m in MODES}
    best_cos: dict = {}
    for q in qs:
        groups = [{str(p.id) for p in g} for g in resolution[q["id"]]]
        per_q[q["id"]] = {
            "topic": q["topic"],
            "category": q.get("category", "answerable"),
        }
        for mode in MODES:
            runs = []
            for _ in range(a.repeats):
                t = time.perf_counter()
                r = kbsearch.search(
                    db,
                    q["question"],
                    mode=mode,
                    scope=scope,
                    filters=filters,
                    limit=10,
                    candidate_k=s.kb_candidate_k,
                    rrf_k=s.kb_rrf_k,
                    provider=provider,
                    weak_similarity=s.kb_weak_similarity,
                    include_requirements=False,
                )
                lat[mode].append((time.perf_counter() - t) * 1000)
                runs.append(r)
            r = runs[0]
            assert all([i["passage_id"] for i in x.items] == [i["passage_id"] for i in r.items] for x in runs), (
                "non-deterministic ranking"
            )
            entry = {
                "evidence_state": r.evidence_state,
                "top": [
                    {
                        "clause_ref": i["clause_ref"],
                        "document_key": i["location"]["document_key"],
                        "pdf_page": i["location"]["pdf_page_start"],
                    }
                    for i in r.items[:3]
                ],
            }
            if groups:
                entry |= score_question(r.items, groups)
                if q.get("check_manual_verification_flag"):
                    hits = [i for i in r.items if item_ids(i) & set().union(*groups)]
                    entry["manual_verification_flag_shown"] = bool(hits) and all(
                        i["needs_manual_verification"] for i in hits
                    )
            if mode == "semantic":
                best_cos[q["id"]] = max((i["retrieval"]["cosine_similarity"] or 0) for i in r.items) if r.items else 0
            per_q[q["id"]][mode] = entry
    report["memory_mb"]["rss_after_queries"] = round(rss_mb(), 1)

    answerable = [q["id"] for q in qs if q["expected"]]
    abstain = [q["id"] for q in qs if not q["expected"]]
    summary = {}
    for mode in MODES:
        rows = [per_q[i][mode] for i in answerable]
        m = {
            k: mean(rows, k)
            for k in (
                *(f"hit@{k}" for k in KS),
                *(f"recall@{k}" for k in KS),
                "mrr",
                "ndcg@10",
            )
        }
        m["answerable_flagged_insufficient"] = sum(per_q[i][mode]["evidence_state"] != "candidates" for i in answerable)
        m["no_evidence_correctly_flagged"] = sum(per_q[i][mode]["evidence_state"] != "candidates" for i in abstain)
        m["latency_ms"] = {
            "p50": pct(lat[mode], 50),
            "p95": pct(lat[mode], 95),
            "max": round(max(lat[mode]), 2),
            "n": len(lat[mode]),
        }
        summary[mode] = m
    by_topic = {}
    for q in qs:
        if q["expected"]:
            by_topic.setdefault(q["topic"], []).append(q["id"])
    report["summary"] = {
        "questions": len(qs),
        "answerable": len(answerable),
        "no_evidence_or_coverage_gap": len(abstain),
        "by_mode": summary,
        "hybrid_hit@5_by_topic": {t: mean([per_q[i]["hybrid"] for i in ids], "hit@5") for t, ids in by_topic.items()},
    }
    report["per_question"] = per_q

    # --- weak-similarity calibration (hybrid abstention) --------------------------------------------------
    calib = []
    for thr in THRESHOLDS:
        ok_ans = ok_abs = 0
        for q in qs:
            r = kbsearch.search(
                db,
                q["question"],
                mode="hybrid",
                scope=scope,
                filters=filters,
                limit=10,
                candidate_k=s.kb_candidate_k,
                rrf_k=s.kb_rrf_k,
                provider=provider,
                weak_similarity=thr,
                include_requirements=False,
            )
            if q["expected"]:
                ok_ans += r.evidence_state == "candidates"
            else:
                ok_abs += r.evidence_state != "candidates"
        calib.append(
            {
                "threshold": thr,
                "answerable_kept": ok_ans,
                "of_answerable": len(answerable),
                "no_evidence_flagged": ok_abs,
                "of_no_evidence": len(abstain),
                "balanced_accuracy": round((ok_ans / len(answerable) + ok_abs / len(abstain)) / 2, 4),
            }
        )
    report["weak_similarity_calibration"] = {
        "top1_cosine_answerable": sorted(round(best_cos[i], 4) for i in answerable),
        "top1_cosine_no_evidence": sorted(round(best_cos[i], 4) for i in abstain),
        "grid": calib,
        "caveat": f"{len(abstain)} no-evidence questions only: a development calibration, not a validated threshold.",
    }

    # --- evidence and citation verification ----------------------------------------------------------------
    ev = {
        "expected_quotes_verified": 0,
        "expected_quotes_total": 0,
        "negative_controls_failed_correctly": 0,
        "negative_controls_total": 0,
        "result_citations_verified": 0,
        "result_citations_total": 0,
        "failures": [],
    }
    for q in qs:
        for exp, group in zip(q["expected"], resolution[q["id"]], strict=True):
            for p in group:
                ev["expected_quotes_total"] += 1
                quote = exp["quote"]  # verbatim fixture quote (exact or normalised match)
                res = evidence.verify(
                    db,
                    evidence.Citation(
                        passage_id=p.id,
                        quote=quote,
                        pdf_page=p.pdf_page_start,
                        clause_ref=p.clause_ref,
                    ),
                )
                if res["evidence_check"] == evidence.EVIDENCE_VERIFIED:
                    ev["expected_quotes_verified"] += 1
                else:
                    ev["failures"].append(
                        {
                            "q": q["id"],
                            "uid": p.passage_uid,
                            "result": res["evidence_check"],
                        }
                    )
                negs = [
                    evidence.Citation(passage_id=p.id, quote=quote + " notwithstanding nothing"),
                    evidence.Citation(passage_uid="0" * 32, quote=quote),
                ]
                if p.pdf_page_start:
                    negs.append(evidence.Citation(passage_id=p.id, quote=quote, pdf_page=p.pdf_page_start + 50))
                for n in negs:
                    ev["negative_controls_total"] += 1
                    ev["negative_controls_failed_correctly"] += evidence.verify(db, n)["evidence_check"].startswith(
                        "Failed ("
                    )
        if not q["expected"]:
            continue
        r = kbsearch.search(
            db,
            q["question"],
            mode="hybrid",
            scope=scope,
            filters=filters,
            limit=3,
            candidate_k=s.kb_candidate_k,
            rrf_k=s.kb_rrf_k,
            provider=provider,
            weak_similarity=s.kb_weak_similarity,
            include_requirements=False,
        )
        for it in r.items:
            line = next(
                (ln for ln in it["text"].splitlines() if len(ln.strip()) > 10),
                it["text"],
            )[:80]
            ev["result_citations_total"] += 1
            res = evidence.verify(
                db,
                evidence.Citation(
                    passage_id=uuid.UUID(it["passage_id"]),
                    quote=line,
                    pdf_page=it["location"]["pdf_page_start"],
                    printed_page=None,
                    clause_ref=it["clause_ref"],
                ),
            )
            ev["result_citations_verified"] += res["evidence_check"] == evidence.EVIDENCE_VERIFIED
            if res["evidence_check"] != evidence.EVIDENCE_VERIFIED:
                ev["failures"].append(
                    {
                        "q": q["id"],
                        "uid": it["passage_uid"],
                        "result": res["evidence_check"],
                    }
                )
    report["evidence_verification"] = ev

    # --- embedding throughput and exact-vector latency ----------------------------------------------------------
    texts = [
        ((c + "\n") if c else "") + t
        for c, t in db.execute(
            select(KbPassage.context, KbPassage.passage_text)
            .where(KbPassage.embed.is_(True))
            .order_by(KbPassage.passage_uid)
            .limit(256)
        ).all()
    ]
    t = time.perf_counter()
    provider.embed_documents(texts)
    dt = time.perf_counter() - t
    qlat = []
    for q in qs:
        t = time.perf_counter()
        provider.embed_query(q["question"])
        qlat.append((time.perf_counter() - t) * 1000)
    vlat = []
    for q in qs:
        vec = provider.embed_query(q["question"])

        class _P:
            spec = provider.spec

            @staticmethod
            def embed_query(_t, v=vec):
                return v

        t = time.perf_counter()
        kbsearch.semantic_ranking(db, _P(), "x", scope, filters, s.kb_candidate_k)
        vlat.append((time.perf_counter() - t) * 1000)
    n_emb = db.execute(select(KbEmbedding.passage_id)).all()
    report["embedding"] = {
        "documents_embedded": len(texts),
        "seconds": round(dt, 2),
        "passages_per_second": round(len(texts) / dt, 1),
        "query_embedding_ms": {"p50": pct(qlat, 50), "p95": pct(qlat, 95)},
        "exact_vector_search_ms": {
            "p50": pct(vlat, 50),
            "p95": pct(vlat, 95),
            "vectors": len(n_emb),
        },
    }
    report["memory_mb"]["rss_end"] = round(rss_mb(), 1)
    report["memory_mb"]["peak_rss"] = round(peak_mb(), 1)
    db.rollback()
    db.close()
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=False) + "\n")
    print(
        json.dumps(
            {
                "summary": report["summary"],
                "calibration": report["weak_similarity_calibration"]["grid"],
                "evidence": {k: v for k, v in ev.items() if k != "failures"},
                "failures": ev["failures"][:5],
                "embedding": report["embedding"],
                "memory": report["memory_mb"],
                "cold": report["cold_start_ms"],
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
