"""DOCX extraction (stdlib zipfile + defusedxml). Runs inside the limited child process.

Locations are recorded as body block / table / row / cell indices - DOCX has no fixed pages,
so no page numbers are produced. Macros are refused before parsing; external relationships
(links, linked images, templates) are recorded but never fetched; fields are not evaluated.
"""

from __future__ import annotations

import zipfile

EXTRACTOR = "docx-ooxml"
EXTRACTOR_VERSION = "docx-extract-1"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
R_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _safe_read(z: zipfile.ZipFile, name: str, max_member: int) -> bytes | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > max_member:
        raise ValueError(f"member {name} too large")
    return z.read(name)


def _para_text(p) -> str:
    out: list[str] = []

    def walk(el):
        for ch in el:
            tag = ch.tag
            if tag == MC + "Fallback":
                continue  # Choice content already captured; avoid duplicate text-box text
            if tag == W + "t":
                out.append(ch.text or "")
            elif tag == W + "tab":
                out.append("\t")
            elif tag in (W + "br", W + "cr"):
                out.append("\n")
            elif tag == W + "noBreakHyphen":
                out.append("-")
            elif tag == W + "sym":
                out.append("□")  # symbol-font glyph (often a checkbox) - recorded as a box
            elif tag == W + "del":
                continue  # tracked deletion: not part of the current text
            else:
                walk(ch)

    walk(p)
    return "".join(out)


def _style(p) -> str | None:
    ppr = p.find(W + "pPr")
    if ppr is None:
        return None
    st = ppr.find(W + "pStyle")
    return st.get(W + "val") if st is not None else None


def _numbered(p) -> bool:
    ppr = p.find(W + "pPr")
    return ppr is not None and ppr.find(W + "numPr") is not None


def extract(path: str, *, max_uncompressed: int, max_members: int) -> dict:
    from defusedxml import ElementTree as ET  # imported in the child only

    units: list[dict] = []
    warnings: list[str] = []
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        if len(infos) > max_members:
            return {"error": {"code": "too_many_members", "message": "DOCX has too many parts"}}
        total = sum(i.file_size for i in infos)
        if total > max_uncompressed:
            return {"error": {"code": "decompression_limit", "message": "DOCX expands beyond the configured limit"}}
        for i in infos:
            if i.compress_size and i.file_size / i.compress_size > 200:
                return {
                    "error": {"code": "compression_ratio", "message": "Suspicious compression ratio (zip bomb guard)"}
                }
        names = {i.filename for i in infos}
        activex = sum(1 for n in names if n.startswith("word/activeX/"))
        if activex:
            warnings.append(f"{activex} ActiveX control parts present (not executed, not parsed)")
        external = []
        for rel in sorted(n for n in names if n.endswith(".rels")):
            data = _safe_read(z, rel, max_uncompressed)
            root = ET.fromstring(data, forbid_dtd=True)
            for r in root.iter(R_NS + "Relationship"):
                if r.get("TargetMode") == "External":
                    external.append({"part": rel, "type": (r.get("Type") or "").rsplit("/", 1)[-1]})
        doc = ET.fromstring(_safe_read(z, "word/document.xml", max_uncompressed), forbid_dtd=True)
        body = doc.find(W + "body")
        seq = 0
        block = 0
        table_no = 0

        def add(**u):
            nonlocal seq
            u["seq"] = seq
            seq += 1
            units.append(u)

        def emit_table(tbl, table_idx: int, depth: int):
            for r_i, tr in enumerate(tbl.findall(W + "tr")):
                for c_i, tc in enumerate(tr.findall(W + "tc")):
                    texts = []
                    for el in tc:
                        if el.tag == W + "p":
                            texts.append(_para_text(el))
                        elif el.tag == W + "tbl":
                            warnings.append(f"nested table in table {table_idx} r{r_i} c{c_i}: flattened")
                            for ntr in el.findall(W + "tr"):
                                texts.append(
                                    " | ".join(
                                        "\n".join(_para_text(p) for p in ntc.findall(W + "p"))
                                        for ntc in ntr.findall(W + "tc")
                                    )
                                )
                    add(
                        unit_type="docx_table_cell",
                        table_index=table_idx,
                        row=r_i,
                        col=c_i,
                        raw_text="\n".join(texts),
                        style=None,
                        numbered=False,
                        block=None,
                    )

        def walk_body(container):
            nonlocal block, table_no
            for el in container:
                if el.tag == W + "p":
                    add(
                        unit_type="docx_paragraph",
                        block=block,
                        raw_text=_para_text(el),
                        style=_style(el),
                        numbered=_numbered(el),
                        table_index=None,
                        row=None,
                        col=None,
                    )
                    block += 1
                elif el.tag == W + "tbl":
                    emit_table(el, table_no, 0)
                    table_no += 1
                    block += 1
                elif el.tag == W + "sdt":
                    content = el.find(W + "sdtContent")
                    if content is not None:
                        walk_body(content)

        if body is not None:
            walk_body(body)
        for part, utype in (("word/footnotes.xml", "docx_footnote"), ("word/endnotes.xml", "docx_endnote")):
            data = _safe_read(z, part, max_uncompressed)
            if not data:
                continue
            root = ET.fromstring(data, forbid_dtd=True)
            for fn in root:
                fid = fn.get(W + "id")
                if fid is not None and int(fid) <= 0:
                    continue  # separator placeholders
                text = "\n".join(_para_text(p) for p in fn.iter(W + "p"))
                add(
                    unit_type=utype,
                    block=int(fid) if fid else None,
                    raw_text=text,
                    style=None,
                    numbered=False,
                    table_index=None,
                    row=None,
                    col=None,
                )
        for name in sorted(n for n in names if n.startswith("word/header") or n.startswith("word/footer")):
            if not name.endswith(".xml"):
                continue
            root = ET.fromstring(_safe_read(z, name, max_uncompressed), forbid_dtd=True)
            text = "\n".join(t for t in (_para_text(p) for p in root.iter(W + "p")) if t.strip())
            if text.strip():
                add(
                    unit_type="docx_header_footer",
                    block=None,
                    raw_text=text,
                    style=name.split("/")[-1],
                    numbered=False,
                    table_index=None,
                    row=None,
                    col=None,
                )
    for u in units:
        u["quality"] = "ok" if u["raw_text"].strip() else "empty"
    return {
        "document": {
            "paragraph_blocks": block,
            "tables": table_no,
            "external_relationships": external,
            "activex_parts": activex,
            "warnings": warnings,
        },
        "units": units,
    }
