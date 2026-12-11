"""Deterministic text normalisation with an offset map back to the raw text.

Raw extracted text is stored unchanged. Normalised text is derived from it for matching and
retrieval; ``norm_map[i]`` is the raw offset of normalised character ``i`` so any normalised
match can be reported (and re-verified) at its exact raw location.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

NORMALIZER_VERSION = "textnorm-1"

_TRANSLATE = {
    "‘": "'",
    "’": "'",
    "‚": "'",
    "‛": "'",
    "′": "'",
    "“": '"',
    "”": '"',
    "„": '"',
    "″": '"',
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "-",
    "―": "-",
    "−": "-",
    " ": " ",
    " ": " ",
    " ": " ",
    " ": " ",
    " ": " ",
    "\t": " ",
    "\r": " ",
    "•": "*",
    "●": "*",
    "▪": "*",
    "": "*",
    "": "*",
}
_DROP = {"­", "​", "‌", "‍", "﻿"}


@dataclass(frozen=True)
class Normalized:
    text: str
    raw_offsets: list[int]  # len == len(text); raw index of each normalised char

    def raw_span(self, start: int, end: int) -> tuple[int, int]:
        """Raw [start, end) covering normalised [start, end)."""
        if start >= end:
            raise ValueError("empty span")
        return self.raw_offsets[start], self.raw_offsets[end - 1] + 1


def normalize(raw: str) -> Normalized:
    """NFKC, unify quotes/dashes/bullets, drop soft hyphens and zero-width characters, join
    words hyphenated across a line break ("partici-\\npants" -> "participants"), collapse all
    whitespace runs (including newlines) to one space, lower-case nothing (case is kept)."""
    out: list[str] = []
    offs: list[int] = []
    n = len(raw)
    i = 0
    pending_space_at = -1
    while i < n:
        ch = raw[i]
        if ch in _DROP:
            i += 1
            continue
        # hyphenation across line break: letter '-' newline letter(lowercase)
        if ch == "-" and i + 1 < n and raw[i + 1] == "\n" and out and out[-1].isalpha():
            j = i + 1
            while j < n and raw[j] in " \n\t":
                j += 1
            if j < n and raw[j].islower():
                i = j
                continue
        if ch.isspace() or ch in ("\t", "\r", " ", " ", " ", " ", " "):
            if out and pending_space_at < 0:
                pending_space_at = i
            i += 1
            continue
        mapped = _TRANSLATE.get(ch)
        if mapped is None:
            mapped = unicodedata.normalize("NFKC", ch)
        if mapped == " ":
            if out and pending_space_at < 0:
                pending_space_at = i
            i += 1
            continue
        if pending_space_at >= 0:
            out.append(" ")
            offs.append(pending_space_at)
            pending_space_at = -1
        for m in mapped:
            out.append(m)
            offs.append(i)
        i += 1
    return Normalized("".join(out), offs)


def lower_same_length(text: str) -> str:
    """Lower-case character by character, keeping length (and therefore offsets) unchanged."""
    out = []
    for ch in text:
        lo = ch.lower()
        out.append(lo if len(lo) == 1 else ch)
    return "".join(out)
