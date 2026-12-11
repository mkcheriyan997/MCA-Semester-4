"""Okapi BM25 keyword retrieval with a reproducible tokenizer (pure Python, no ts_rank).

Scoring (Robertson/Sparck Jones with the non-negative Lucene IDF):
    idf(t)   = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
    score(d) = sum_t qtf(t) * idf(t) * tf(t,d) * (k1 + 1) / (tf(t,d) + k1 * (1 - b + b * |d| / avgdl))
Statistics (N, df, avgdl) are computed over the passages the caller is ALLOWED to see, so scores
and counts never depend on another institution's content. Ties break on the caller-supplied
stable order key.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.modules.knowledge.textnorm import lower_same_length, normalize

TOKENIZER_VERSION = "kbtok-1"
K1 = 1.2
B = 0.75

# Small, deliberate stop list: negations and modal verbs are KEPT (they carry normative meaning).
STOPWORDS = frozenset(
    "a an and are as at be been being by for from has have in into is it its of on or that the their "
    "there these this those to was were which with".split()
)
_REQ_ID = r"[a-z]{2,4}[0-9]?-[0-9]{2,3}(?:\.[0-9]{1,2})?(?:-r[0-9])?"
_FR_ID = r"fr-[a-z]{2,4}-[0-9]{2}(?:-r[0-9])?"
_CLAUSE = r"[0-9]{1,2}(?:\.[0-9]{1,2}){1,3}"
_TOKEN = re.compile(rf"(?P<fr>{_FR_ID})|(?P<req>{_REQ_ID})|(?P<clause>{_CLAUSE})|(?P<word>[a-z][a-z0-9']*|[0-9]+)")
_COMPOUND = re.compile(
    r"\b(box|table|annex|annexure|appendix|section|form|figure|chapter)\s+([0-9]{1,2}(?:\.[0-9]{1,2})?)\b"
)


def stem(word: str) -> str:
    """Conservative deterministic suffix stripping (kbtok-1). Not Porter: keeps short words and
    domain abbreviations intact."""
    if len(word) <= 4 or not word.isalpha():
        return word
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("xes", "x"), ("ches", "ch"), ("shes", "sh")):
        if word.endswith(suf):
            return word[: -len(suf)] + rep
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    t = lower_same_length(normalize(text).text).replace("§", " ")
    out: list[str] = []
    for m in _COMPOUND.finditer(t):
        kind = "annex" if m.group(1) in ("annex", "annexure", "appendix") else m.group(1)
        out.append(f"{kind}:{m.group(2)}")
    for m in _TOKEN.finditer(t):
        tok = m.group(0)
        if m.lastgroup == "word":
            tok = tok.strip("'")
            if not tok or tok in STOPWORDS:
                continue
            out.append(stem(tok))
        else:
            out.append(tok)
    return out


def term_frequencies(text: str) -> tuple[dict[str, int], int]:
    toks = tokenize(text)
    return dict(sorted(Counter(toks).items())), len(toks)


@dataclass(frozen=True)
class Doc:
    key: object  # caller's identifier
    order: tuple  # stable tie-break key
    tf: dict[str, int]
    length: int


class BM25Index:
    def __init__(self, docs: Iterable[Doc], k1: float = K1, b: float = B):
        self.docs: list[Doc] = list(docs)
        self.k1, self.b = k1, b
        self.n = len(self.docs)
        self.avgdl = (sum(d.length for d in self.docs) / self.n) if self.n else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for i, d in enumerate(self.docs):
            for term, f in d.tf.items():
                self.postings.setdefault(term, []).append((i, f))

    def idf(self, term: str) -> float:
        df = len(self.postings.get(term, ()))
        return math.log(1.0 + (self.n - df + 0.5) / (df + 0.5))

    def search(self, query: str, limit: int) -> list[tuple[Doc, float]]:
        if not self.n:
            return []
        q = Counter(tokenize(query))
        scores: dict[int, float] = {}
        for term, qtf in q.items():
            plist = self.postings.get(term)
            if not plist:
                continue
            idf = self.idf(term)
            for i, f in plist:
                dl = self.docs[i].length
                denom = f + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
                scores[i] = scores.get(i, 0.0) + qtf * idf * f * (self.k1 + 1) / denom
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], self.docs[kv[0]].order))
        return [(self.docs[i], s) for i, s in ranked[:limit]]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[object]], k: int = 60
) -> list[tuple[object, float, list[int | None]]]:
    """RRF (Cormack et al. 2009): score(d) = sum_r 1 / (k + rank_r(d)), ranks 1-based.

    Returns (key, score, per-list rank or None) sorted by score desc, then best single rank,
    then first-list rank, then key string - fully deterministic. Duplicate keys inside one
    ranking count once (first occurrence)."""
    if k < 1:
        raise ValueError("k must be >= 1")
    ranks: dict[object, list[int | None]] = {}
    for li, ranking in enumerate(rankings):
        seen: set = set()
        for pos, key in enumerate(ranking, start=1):
            if key in seen:
                continue
            seen.add(key)
            ranks.setdefault(key, [None] * len(rankings))[li] = pos
    fused = []
    for key, rs in ranks.items():
        score = sum(1.0 / (k + r) for r in rs if r is not None)
        best = min(r for r in rs if r is not None)
        first = rs[0] if rs[0] is not None else 10**9
        fused.append((key, score, rs, best, first))
    fused.sort(key=lambda x: (-x[1], x[3], x[4], str(x[0])))
    return [(key, score, rs) for key, score, rs, _, _ in fused]
