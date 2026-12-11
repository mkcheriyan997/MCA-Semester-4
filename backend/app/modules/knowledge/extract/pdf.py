"""PDF page-level extraction (pdfplumber/pdfminer). Runs inside the limited child process.

Per PDF page (1-based ``pdf_page``) we emit the raw text as lines joined by ``\\n`` together
with line geometry, font sizes, superscript-marker lines, table regions, image coverage and a
quality label. Printed page labels are read only from the page's own header/footer text;
they are never inferred.
"""

from __future__ import annotations

import re
from collections import Counter

EXTRACTOR = "pdfplumber"
EXTRACTOR_VERSION = "pdf-extract-2"

_ROMAN = r"[ivxlcdm]{1,7}"
_LABEL_PATTERNS = [
    re.compile(rf"^\s*(?P<n>\d{{1,4}}|{_ROMAN})\s*$", re.I),
    re.compile(rf"^\s*(?P<n>\d{{1,4}}|{_ROMAN})\s+[A-Z][A-Z .,&'-]{{6,}}$"),
    re.compile(rf"^[A-Z][A-Z .,&'-]{{6,}}\s+(?P<n>\d{{1,4}}|{_ROMAN})\s*$"),
    re.compile(r"^\s*page\s+(?P<n>\d{1,4})(\s+of\s+\d+)?\s*$", re.I),
]


def _label(text: str) -> str | None:
    for p in _LABEL_PATTERNS:
        m = p.match(text)
        if m:
            return m.group("n")
    return None


def _roman_value(s: str) -> int | None:
    vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    s = s.lower()
    if not s or any(ch not in vals for ch in s):
        return None
    total = 0
    for i, ch in enumerate(s):
        v = vals[ch]
        total += -v if i + 1 < len(s) and vals[s[i + 1]] > v else v
    return total


def _offset(pdf_page: int, label: str) -> tuple[str, int] | None:
    if label.isdigit():
        return ("arabic", pdf_page - int(label))
    v = _roman_value(label)
    return ("roman", pdf_page - v) if v else None


def resolve_labels(candidates: dict[int, list[str]]) -> dict[int, str]:
    """Accept a printed label only when an adjacent page (+-1 or +-2) carries a label with the
    same numbering system and the same pdf-page offset. Isolated or inconsistent candidates
    (e.g. a "SECTION 4" heading) are rejected - printed numbers are never inferred."""
    accepted: dict[int, str] = {}
    for page, labels in candidates.items():
        for lab in labels:
            off = _offset(page, lab)
            if off is None:
                continue
            for d in (-2, -1, 1, 2):
                if any(_offset(page + d, o) == off for o in candidates.get(page + d, [])):
                    accepted[page] = lab
                    break
            if page in accepted:
                break
    return accepted


def _quality(n_chars: int, text: str, image_area_ratio: float, curves: int = 0) -> str:
    """ok | low_quality | mostly_image | scanned_image | vector_outlines | image_partial | empty.
    Pages without a text layer are never treated as understood: scanned images and glyphs drawn
    as vector outlines both need OCR or manual reading."""
    if n_chars == 0:
        if image_area_ratio >= 0.5:
            return "scanned_image"
        if curves >= 200:
            return "vector_outlines"
        if image_area_ratio > 0:
            return "image_partial"
        return "empty"
    letters = sum(ch.isalpha() for ch in text)
    visible = sum(not ch.isspace() for ch in text)
    if "(cid:" in text or "�" in text or (visible and letters / visible < 0.5):
        return "low_quality"
    if n_chars < 40 and image_area_ratio >= 0.5:
        return "mostly_image"
    return "ok"


def extract(path: str, *, max_pages: int) -> dict:
    import pdfplumber  # imported in the child only

    pages_out = []
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages)
        if n > max_pages:
            return {"error": {"code": "too_many_pages", "message": f"{n} pages exceeds the {max_pages}-page limit"}}
        meta = {
            k: str(pdf.metadata.get(k))[:200]
            for k in ("Producer", "Creator", "CreationDate", "ModDate")
            if pdf.metadata.get(k)
        }
        body_sizes: Counter = Counter()
        raw_pages = []
        for idx, pg in enumerate(pdf.pages, start=1):
            w, h = float(pg.width), float(pg.height)
            lines = pg.extract_text_lines(return_chars=True, strip=True)
            img_area = 0.0
            for im in pg.images:
                x0, x1 = max(0.0, im["x0"]), min(w, im["x1"])
                t0, t1 = max(0.0, im["top"]), min(h, im["bottom"])
                if x1 > x0 and t1 > t0:
                    img_area += (x1 - x0) * (t1 - t0)
            tables = []
            try:
                for t in pg.find_tables():
                    x0, top, x1, bottom = t.bbox
                    if (
                        x0 >= -1
                        and x1 <= w + 1
                        and top >= -1
                        and bottom <= h + 1
                        and len(t.rows) >= 2
                        and len(t.columns) >= 2
                    ):
                        tables.append([round(x0, 1), round(top, 1), round(x1, 1), round(bottom, 1)])
            except Exception:  # noqa: BLE001 - table detection is advisory; failure is recorded
                tables = None
            out_lines = []
            for ln in lines:
                sizes = [round(c["size"], 1) for c in ln["chars"] if c["text"].strip()]
                for s in sizes:
                    body_sizes[s] += 1
                out_lines.append(
                    {
                        "text": ln["text"],
                        "top": round(ln["top"], 1),
                        "bottom": round(ln["bottom"], 1),
                        "x0": round(ln["x0"], 1),
                        "x1": round(ln["x1"], 1),
                        "size_min": min(sizes) if sizes else None,
                        "size_max": max(sizes) if sizes else None,
                        "bold": any("Bold" in (c.get("fontname") or "") for c in ln["chars"][:8]),
                    }
                )
            raw_pages.append(
                (idx, w, h, out_lines, img_area / (w * h) if w and h else 0.0, tables, len(pg.chars), len(pg.curves))
            )
        body = body_sizes.most_common(1)[0][0] if body_sizes else 10.0

        # running header/footer text = same (digits removed) text at the page edge on >= 4 pages
        edge_counts: Counter = Counter()
        for _, _w, h, lines, *_ in raw_pages:
            for ln in lines:
                if ln["top"] < h * 0.10 or ln["bottom"] > h * 0.90:
                    edge_counts[re.sub(r"\d+", "#", ln["text"].strip().lower())] += 1
        candidates: dict[int, list[str]] = {}
        for idx, _w, h, lines, *_rest in raw_pages:
            bottom = [ln for ln in lines if ln["bottom"] > h * 0.90]
            top = [ln for ln in lines if ln["top"] < h * 0.10]
            candidates[idx] = [lab for ln in bottom + top if (lab := _label(ln["text"])) is not None]
        labels = resolve_labels(candidates)
        for idx, w, h, lines, img_ratio, tables, nchars, ncurves in raw_pages:
            label = labels.get(idx)
            text_parts = []
            pos = 0
            for ln in lines:
                at_edge = ln["top"] < h * 0.10 or ln["bottom"] > h * 0.90
                key = re.sub(r"\d+", "#", ln["text"].strip().lower())
                ln["furniture"] = bool(at_edge and (edge_counts[key] >= 4 or _label(ln["text"]) is not None))
                ln["marker"] = bool(
                    ln["size_max"] is not None
                    and ln["size_max"] < body * 0.7
                    and re.fullmatch(r"[\d ,*†‡]+", ln["text"].strip())
                )
                cy = (ln["top"] + ln["bottom"]) / 2
                ln["in_table"] = bool(tables and any(t[1] <= cy <= t[3] for t in tables))
                ln["start"] = pos
                ln["end"] = pos + len(ln["text"])
                text_parts.append(ln["text"])
                pos = ln["end"] + 1
            raw = "\n".join(text_parts)
            pages_out.append(
                {
                    "unit_type": "pdf_page",
                    "pdf_page": idx,
                    "printed_page": label,
                    "printed_page_method": "page_text_header_footer_consistent_run" if label else None,
                    "printed_page_candidates": candidates.get(idx) or [],
                    "raw_text": raw,
                    "quality": _quality(nchars, raw, img_ratio, ncurves),
                    "flags": {
                        "image_area_ratio": round(img_ratio, 3),
                        "vector_curves": ncurves,
                        "tables": tables,
                        "table_detection_failed": tables is None,
                        "page_size": [round(w, 1), round(h, 1)],
                    },
                    "lines": lines,
                }
            )
    return {"document": {"page_count": n, "metadata": meta, "body_font_size": body}, "units": pages_out}
