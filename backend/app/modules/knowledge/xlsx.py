"""Deterministic, read-only XLSX reader (stdlib zipfile + defusedxml).

Cells are placed by their own ``r`` reference (e.g. ``AB12``), so gaps never shift columns.
Shared strings and inline strings are both supported; formulas are never evaluated (the cached
value is read). Rich-text runs are concatenated in order.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterator
from pathlib import Path

from defusedxml import ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_REF = re.compile(r"^([A-Z]+)(\d+)$")


def _col(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(NS + "t"))


class Workbook:
    def __init__(self, path: Path, *, max_member_bytes: int = 512 * 1024 * 1024):
        self.path = Path(path)
        self.z = zipfile.ZipFile(self.path)
        for i in self.z.infolist():
            if i.file_size > max_member_bytes:
                raise ValueError("workbook member exceeds size limit")
        wb = ET.fromstring(self.z.read("xl/workbook.xml"), forbid_dtd=True)
        rels = ET.fromstring(self.z.read("xl/_rels/workbook.xml.rels"), forbid_dtd=True)
        targets = {r.get("Id"): r.get("Target") for r in rels.iter(PKG + "Relationship")}
        self.sheets: dict[str, str] = {}
        for sh in wb.iter(NS + "sheet"):
            t = targets[sh.get(RNS + "id")]
            t = t.lstrip("/")
            self.sheets[sh.get("name")] = t if t.startswith("xl/") else "xl/" + t
        self.shared: list[str] = []
        if "xl/sharedStrings.xml" in self.z.namelist():
            sst = ET.fromstring(self.z.read("xl/sharedStrings.xml"), forbid_dtd=True)
            self.shared = [_text(si) for si in sst.iter(NS + "si")]

    def close(self) -> None:
        self.z.close()

    def rows(self, sheet: str) -> Iterator[list[str]]:
        root = ET.fromstring(self.z.read(self.sheets[sheet]), forbid_dtd=True)
        for row in root.iter(NS + "row"):
            cells: dict[int, str] = {}
            for c in row.iter(NS + "c"):
                m = _REF.match(c.get("r") or "")
                if not m:
                    continue
                typ = c.get("t")
                if typ == "inlineStr":
                    isel = c.find(NS + "is")
                    val = _text(isel) if isel is not None else ""
                else:
                    v = c.find(NS + "v")
                    val = v.text if v is not None and v.text is not None else ""
                    if typ == "s" and val != "":
                        val = self.shared[int(val)]
                cells[_col(m.group(1))] = val
            if cells:
                width = max(cells) + 1
                yield [cells.get(i, "") for i in range(width)]

    def records(self, sheet: str) -> tuple[list[str], list[dict[str, str]]]:
        it = self.rows(sheet)
        header = [h.strip() for h in next(it)]
        out = []
        for r in it:
            if not any(x.strip() for x in r):
                continue
            out.append({h: (r[i] if i < len(r) else "") for i, h in enumerate(header) if h})
        return header, out
