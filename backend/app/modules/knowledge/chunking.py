"""Structure-aware chunking of extracted units into verifiable passages (pure, deterministic).

A passage's text is exactly ``"\\n".join(unit.raw_text[start:end] for (unit, start, end) in
segments)``: it can always be re-derived from the stored raw extraction and re-hashed. Running
headers/footers and superscript citation markers are excluded from passages (markers are kept
as ``reference_markers``). Context (section path) is stored separately and is NOT part of the
verified text.

PDF guidelines: a block starts at a ``SECTION n`` heading, a numbered clause (``4.6.3``) of the
current section, ``Box n.n``, ``Table n.n``, a back-matter heading, or (in references) a numbered
entry. Other documents (forms, scanned-but-partly-text PDFs): heading lines and a token budget.
DOCX: paragraphs grouped under headings; every table row is one passage (cells = segments).

Provisions longer than the embedding limit become a parent (kept whole, not embedded) plus
children split at line boundaries. Nothing is truncated.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field

CHUNKER_VERSION = "struct-chunk-1"

_SECTION = re.compile(r"^SECTION\s+(\d{1,2})\b")
_CLAUSE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,3})\s+\S")
_BOX = re.compile(r"^Box\s+(\d{1,2}\.\d{1,2})\b")
_TABLE = re.compile(r"^Table\s+(\d{1,2}\.\d{1,2})\b")
_BACKMATTER = re.compile(
    r"^(List of references|Suggested further reading|Abbreviations and acronyms|Glossary|"
    r"Annex(?:ure)?\s+\d+\b.*)\s*$",
    re.I,
)
_REF_ENTRY = re.compile(r"^(\d{1,3})\.?\s+\S")
_UPPER_HEADING = re.compile(r"^(?:\d{1,2}\.\s*)?[A-Z][A-Z0-9 ,&/()'\-:]{5,90}$")


@dataclass
class Line:
    unit_seq: int
    start: int
    end: int
    text: str
    pdf_page: int | None
    printed_page: str | None
    in_table: bool = False
    bold: bool = False
    page_quality: str = "ok"
    markers: list[str] = field(default_factory=list)


@dataclass
class Block:
    kind: str
    clause_ref: str | None
    heading: str | None
    section_path: list[str]
    lines: list[Line]
    docx_location: str | None = None
    extra_reasons: list[str] = field(default_factory=list)


@dataclass
class Passage:
    uid: str
    seq: int
    kind: str
    clause_ref: str | None
    heading: str | None
    section_path: list[str]
    context: str
    text: str
    text_sha256: str
    segments: list[list[int]]
    pdf_page_start: int | None
    pdf_page_end: int | None
    printed_page_start: str | None
    printed_page_end: str | None
    docx_location: str | None
    token_count: int
    embed: bool
    parent_uid: str | None
    part_index: int | None
    reference_markers: list[str]
    needs_manual_verification: bool
    verification_reasons: list[str]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def segments_of(lines: list[Line]) -> list[list[int]]:
    segs: list[list[int]] = []
    prev: Line | None = None
    for ln in lines:
        if segs and prev is not None and prev.unit_seq == ln.unit_seq and ln.start == prev.end + 1:
            segs[-1][2] = ln.end  # contiguous in raw text (joined by one newline)
        else:
            segs.append([ln.unit_seq, ln.start, ln.end])
        prev = ln
    return segs


def text_from_segments(raw_by_unit: dict[int, str], segments: list[list[int]]) -> str:
    return "\n".join(raw_by_unit[u][s:e] for u, s, e in segments)


# ----------------------------------------------------------------------------------- PDF


def pdf_lines(units: list[dict]) -> list[Line]:
    out: list[Line] = []
    for u in units:
        if u.get("unit_type") != "pdf_page":
            continue
        pending: list[str] = []
        body: list[Line] = []
        for ln in u.get("lines", []):
            if ln.get("furniture"):
                continue
            if ln.get("marker"):
                nums = re.findall(r"\d+|[*†‡]", ln["text"])
                # attach to the body line just below (superscripts sit slightly above the baseline)
                pending.append((ln["top"], nums))  # type: ignore[arg-type]
                continue
            if not ln["text"].strip():
                continue
            body.append(
                Line(
                    unit_seq=u["seq"],
                    start=ln["start"],
                    end=ln["end"],
                    text=ln["text"],
                    pdf_page=u.get("pdf_page"),
                    printed_page=u.get("printed_page"),
                    in_table=bool(ln.get("in_table")),
                    bold=bool(ln.get("bold")),
                    page_quality=u.get("quality", "ok"),
                )
            )
            body[-1]._top = ln["top"]  # type: ignore[attr-defined]
        for top, nums in pending:  # type: ignore[misc]
            if not body:
                continue
            target = min(body, key=lambda b: (abs(b._top - top - 4), b._top))  # type: ignore[attr-defined]
            target.markers.extend(n for n in nums if n.isdigit())
        out.extend(body)
    return out


def pdf_blocks(lines: list[Line], *, guideline_structure: bool) -> list[Block]:
    blocks: list[Block] = []
    section: str | None = None
    section_title: str | None = None
    clause_titles: dict[str, str] = {}
    mode = "front"  # front | body | backmatter | references
    back_heading: str | None = None
    cur: Block | None = None

    def start(kind: str, ref: str | None, heading: str | None, path: list[str]) -> Block:
        nonlocal cur
        cur = Block(kind=kind, clause_ref=ref, heading=heading, section_path=path, lines=[])
        blocks.append(cur)
        return cur

    def path_for(ref: str) -> list[str]:
        parts = ref.split(".")
        anc = [".".join(parts[:i]) for i in range(2, len(parts))]
        p = [f"Section {section} {section_title or ''}".strip()] if section else []
        p += [f"{a} {clause_titles[a]}".strip() if a in clause_titles else a for a in anc]
        return p

    i = 0
    while i < len(lines):
        ln = lines[i]
        t = ln.text.strip()
        if guideline_structure:
            m = _SECTION.match(t)
            if m:
                section = m.group(1)
                title_lines = []
                j = i + 1
                while (
                    j < len(lines)
                    and lines[j].text.strip().isupper()
                    and len(title_lines) < 3
                    and not _CLAUSE.match(lines[j].text.strip())
                ):
                    title_lines.append(lines[j].text.strip())
                    j += 1
                section_title = " ".join(title_lines).title() if title_lines else None
                mode = "body"
                b = start("heading", f"Section {section}", f"Section {section} {section_title or ''}".strip(), [])
                b.lines.extend(lines[i:j])
                i = j
                continue
            if mode in ("body", "backmatter", "references") and _BACKMATTER.match(t) and len(t) < 90:
                back_heading = t
                mode = "references" if t.lower().startswith("list of references") else "backmatter"
                section, section_title = None, None
                start("heading", None, t, [])
                cur.lines.append(ln)
                i += 1
                continue
            if mode == "body":
                m = _CLAUSE.match(t)
                if m and (section is None or m.group(1).split(".")[0] == section):
                    ref = m.group(1)
                    clause_titles.setdefault(ref, t[len(ref) :].strip()[:80])
                    start("provision", ref, f"Section {section} {section_title or ''}".strip(), path_for(ref))
                    cur.lines.append(ln)
                    i += 1
                    continue
                boxed = None
                for rx, kind in ((_BOX, "box"), (_TABLE, "table")):
                    bm = rx.match(t)
                    if bm:
                        boxed = (kind, f"{kind.title()} {bm.group(1)}")
                        break
                if boxed:
                    sec = f"Section {section} {section_title or ''}".strip()
                    start(boxed[0], boxed[1], sec, [sec])
                    cur.lines.append(ln)
                    i += 1
                    continue
            if mode == "references":
                m = _REF_ENTRY.match(t)
                if m:
                    start("reference", m.group(1), back_heading, [back_heading or "References"])
                    cur.lines.append(ln)
                    i += 1
                    continue
        else:
            if _UPPER_HEADING.match(t) and len(t.split()) <= 12:
                start("heading", None, t, [])
                cur.lines.append(ln)
                i += 1
                continue
        if cur is None or cur.kind == "heading":
            if cur is not None:
                heading = cur.heading
            else:
                heading = "Front matter" if guideline_structure and mode == "front" else None
            start("paragraph", None, heading, [heading] if heading else [])
        cur.lines.append(ln)
        i += 1
    return blocks


# ---------------------------------------------------------------------------------- DOCX


def docx_blocks(units: list[dict]) -> list[Block]:
    blocks: list[Block] = []
    heading: str | None = None
    cur: Block | None = None
    rows: dict[tuple[int, int], Block] = {}
    for u in units:
        text = u["raw_text"]
        if u["unit_type"] == "docx_paragraph":
            if not text.strip():
                cur = None  # blank paragraph ends a group
                continue
            style = (u.get("style") or "").lower()
            ln = Line(u["seq"], 0, len(text), text, None, None)
            if style.startswith("heading") or style == "title":
                heading = text.strip()
                blocks.append(Block("heading", None, heading, [], [ln], docx_location=f"paragraph {u['block']}"))
                cur = None
                continue
            if cur is None or cur.kind != "paragraph":
                cur = Block(
                    "paragraph",
                    None,
                    heading,
                    [heading] if heading else [],
                    [],
                    docx_location=f"paragraph {u['block']}",
                )
                blocks.append(cur)
            else:
                cur.docx_location = cur.docx_location.split("-")[0] + f"-{u['block']}"
            cur.lines.append(ln)
        elif u["unit_type"] == "docx_table_cell":
            cur = None
            if not text.strip():
                continue
            key = (u["table_index"], u["row"])
            b = rows.get(key)
            if b is None:
                b = Block(
                    "form_table_row",
                    None,
                    heading,
                    [heading] if heading else [],
                    [],
                    docx_location=f"table {u['table_index'] + 1}, row {u['row'] + 1}",
                )
                rows[key] = b
                blocks.append(b)
            b.lines.append(Line(u["seq"], 0, len(text), text, None, None))
        elif u["unit_type"] in ("docx_footnote", "docx_endnote", "docx_header_footer"):
            cur = None
            if not text.strip():
                continue
            kind = "footnote" if u["unit_type"] != "docx_header_footer" else "header_footer"
            where = u.get("block") if u.get("block") is not None else u.get("style")
            loc = f"{u['unit_type'].replace('docx_', '')} {where}"
            blocks.append(
                Block(
                    kind,
                    str(u.get("block")) if u.get("block") is not None else None,
                    heading,
                    [],
                    [Line(u["seq"], 0, len(text), text, None, None)],
                    docx_location=loc,
                )
            )
    return blocks


# --------------------------------------------------------------------------- passages


def _split_lines(lines: list[Line], budget: int, count: Callable[[str], int], context: str) -> list[list[Line]]:
    parts: list[list[Line]] = []
    cur: list[Line] = []
    for ln in lines:
        trial = cur + [ln]
        if cur and count(context + "\n" + "\n".join(x.text for x in trial)) > budget:
            parts.append(cur)
            cur = [ln]
        else:
            cur = trial
    if cur:
        parts.append(cur)
    return parts


def _sub_line_split(ln: Line, budget: int, count: Callable[[str], int], context: str) -> list[Line]:
    """A single line longer than the budget (rare: DOCX cells/paragraphs) is split at word
    boundaries into raw sub-spans."""
    pieces: list[Line] = []
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", ln.text)]
    s0 = None
    last_end = None
    for ws, we in words:
        if s0 is None:
            s0 = ws
        if last_end is not None and count(context + "\n" + ln.text[s0:we]) > budget:
            pieces.append(
                Line(
                    ln.unit_seq,
                    ln.start + s0,
                    ln.start + last_end,
                    ln.text[s0:last_end],
                    ln.pdf_page,
                    ln.printed_page,
                    ln.in_table,
                    ln.bold,
                    ln.page_quality,
                    [],
                )
            )
            s0 = ws
        last_end = we
    if s0 is not None and last_end is not None:
        pieces.append(
            Line(
                ln.unit_seq,
                ln.start + s0,
                ln.start + last_end,
                ln.text[s0:last_end],
                ln.pdf_page,
                ln.printed_page,
                ln.in_table,
                ln.bold,
                ln.page_quality,
                list(ln.markers),
            )
        )
    return pieces


def build_passages(
    blocks: list[Block],
    raw_by_unit: dict[int, str],
    *,
    version_sha256: str,
    count_tokens: Callable[[str], int],
    max_tokens: int,
    paragraph_target_tokens: int,
    token_model: str,
    pipeline: str = "",
) -> list[Passage]:
    out: list[Passage] = []

    def uid_for(kind: str, ref: str | None, segs: list[list[int]], text_sha: str) -> str:
        basis = json.dumps([version_sha256, CHUNKER_VERSION, pipeline, token_model, kind, ref, segs, text_sha])
        return hashlib.sha256(basis.encode()).hexdigest()[:32]

    def make(b: Block, lines: list[Line], *, embed: bool, parent: str | None, part: int | None, kind: str) -> Passage:
        segs = segments_of(lines)
        text = text_from_segments(raw_by_unit, segs)
        context = " > ".join(x for x in b.section_path if x)
        reasons = list(b.extra_reasons)
        if any(ln.in_table for ln in lines):
            reasons.append("table_layout_reading_order")
        if any(ln.page_quality not in ("ok",) for ln in lines):
            reasons.append("page_extraction_quality")
        if b.kind in ("box", "table") and "table_layout_reading_order" not in reasons:
            reasons.append("boxed_or_tabular_content")
        pages = [ln.pdf_page for ln in lines if ln.pdf_page is not None]
        printed = [ln.printed_page for ln in lines if ln.pdf_page is not None]
        text_sha = sha256_text(text)
        return Passage(
            uid=uid_for(kind, b.clause_ref, segs, text_sha),
            seq=len(out),
            kind=kind,
            clause_ref=b.clause_ref,
            heading=b.heading,
            section_path=b.section_path,
            context=context,
            text=text,
            text_sha256=text_sha,
            segments=segs,
            pdf_page_start=min(pages) if pages else None,
            pdf_page_end=max(pages) if pages else None,
            printed_page_start=printed[0] if printed else None,
            printed_page_end=printed[-1] if printed else None,
            docx_location=b.docx_location,
            token_count=count_tokens((context + "\n" if context else "") + text),
            embed=embed,
            parent_uid=parent,
            part_index=part,
            reference_markers=sorted({m for ln in lines for m in ln.markers}, key=lambda x: int(x)),
            needs_manual_verification=bool(reasons),
            verification_reasons=sorted(set(reasons)),
        )

    for b in blocks:
        if not b.lines:
            continue
        context = " > ".join(x for x in b.section_path if x)
        # paragraphs: pack into ~target-sized groups (natural line boundaries)
        groups = [b.lines]
        if b.kind == "paragraph":
            groups = _split_lines(b.lines, paragraph_target_tokens, count_tokens, context)
        for g in groups:
            full = make(b, g, embed=True, parent=None, part=None, kind=b.kind)
            if full.token_count <= max_tokens:
                out.append(full)
                continue
            # too long for the embedding model: parent (whole, not embedded) + linked parts
            full.embed = False
            out.append(full)
            expanded: list[Line] = []
            for ln in g:
                if count_tokens(context + "\n" + ln.text) > max_tokens:
                    expanded.extend(_sub_line_split(ln, max_tokens, count_tokens, context))
                else:
                    expanded.append(ln)
            for k, part_lines in enumerate(_split_lines(expanded, max_tokens, count_tokens, context)):
                p = make(b, part_lines, embed=True, parent=full.uid, part=k + 1, kind=b.kind)
                p.seq = len(out)
                out.append(p)
    return out
