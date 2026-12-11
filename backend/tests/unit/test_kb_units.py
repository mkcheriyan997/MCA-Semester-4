"""F3 pure unit tests: normalisation, BM25/RRF, chunking provenance, file-type guards, XLSX reader,
requirement-location parsing, evidence matching and the 'global' policy scope (no database)."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.ai.embeddings import EmbeddingSpec, HashingEmbedder
from app.engines.authz import policy
from app.engines.authz.model import RoleAssignmentView, Subject
from app.modules.knowledge import bm25, chunking, evidence, links, textnorm
from app.modules.knowledge.extract.filetypes import UnsupportedFile, detect
from app.modules.knowledge.xlsx import Workbook

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 6, 15, 12, 0, tzinfo=IST)


# --- textnorm ----------------------------------------------------------------------------------------
def test_normalize_maps_back_to_raw_offsets():
    raw = "Informed consent — “voluntary” partici-\npants­ must"
    n = textnorm.normalize(raw)
    assert n.text == 'Informed consent - "voluntary" participants must'
    i = n.text.index("participants")
    a, b = n.raw_span(i, i + len("participants"))
    assert raw[a:b] == "partici-\npants"
    assert len(n.raw_offsets) == len(n.text)


def test_normalize_keeps_case_and_real_hyphens():
    assert textnorm.normalize("Re-consent\nREQUIRED").text == "Re-consent REQUIRED"
    assert textnorm.normalize("risk-\nBenefit").text == "risk- Benefit"  # capital after break: not joined
    low = textnorm.lower_same_length("\u0130stanbul ABC")  # 'İ'.lower() is 2 chars: kept as is
    assert len(low) == len("\u0130stanbul ABC") and low.endswith("stanbul abc")


def test_normalize_rejects_empty_span():
    with pytest.raises(ValueError):
        textnorm.normalize("abc").raw_span(1, 1)


# --- BM25 / RRF -----------------------------------------------------------------------------------------
def test_tokenizer_keeps_modals_negations_references():
    toks = bm25.tokenize("The EC shall not approve per Box 4.2 and clause 5.3.1; see FR-AIA-05-R1 and SRC-031.")
    assert "shall" in toks and "not" in toks
    assert "box:4.2" in toks and "5.3.1" in toks
    assert "fr-aia-05-r1" in toks and "src-031" in toks
    assert "the" not in toks and "and" not in toks


def test_stemmer_is_conservative():
    assert bm25.stem("studies") == "study"
    assert bm25.stem("consents") == "consent"
    assert bm25.stem("process") == "process" and bm25.stem("status") == "status"
    assert bm25.stem("ICMR".lower()) == "icmr"


def _index(texts):
    docs = []
    for i, t in enumerate(texts):
        tf, n = bm25.term_frequencies(t)
        docs.append(bm25.Doc(key=i, order=(i,), tf=tf, length=n))
    return bm25.BM25Index(docs)


def test_bm25_ranks_relevant_and_is_deterministic():
    idx = _index(
        [
            "Vulnerable participants require additional protection.",
            "The ethics committee shall review the protocol.",
            "Compensation for research related injury.",
            "The ethics committee composition and quorum.",
        ]
    )
    res = idx.search("ethics committee quorum", 10)
    assert res[0][0].key == 3
    assert [d.key for d, _ in res] == [d.key for d, _ in idx.search("ethics committee quorum", 10)]
    assert idx.search("nonexistentterm", 5) == []
    assert bm25.BM25Index([]).search("x", 5) == []


def test_bm25_ties_break_by_order():
    idx = _index(["alpha beta", "alpha beta", "alpha beta"])
    assert [d.key for d, _ in idx.search("alpha", 3)] == [0, 1, 2]


def test_rrf_fuses_and_counts_duplicates_once():
    fused = bm25.reciprocal_rank_fusion([["a", "b", "c", "a"], ["b", "d"]], k=60)
    keys = [k for k, _, _ in fused]
    assert keys[0] == "b"  # ranks 2 and 1
    assert set(keys) == {"a", "b", "c", "d"}
    score_b = dict((k, s) for k, s, _ in fused)["b"]
    assert score_b == pytest.approx(1 / 62 + 1 / 61)
    ranks_a = dict((k, r) for k, _, r in fused)["a"]
    assert ranks_a == [1, None]
    with pytest.raises(ValueError):
        bm25.reciprocal_rank_fusion([["a"]], k=0)


# --- chunking provenance -------------------------------------------------------------------------------
def test_segments_roundtrip_reconstructs_text_exactly():
    raw = {0: "line one\nline two\nline three", 1: "next unit"}
    lines = [
        chunking.Line(0, 0, 8, "line one", 1, "1"),
        chunking.Line(0, 9, 17, "line two", 1, "1"),
        chunking.Line(1, 0, 9, "next unit", 2, "2"),
    ]
    segs = chunking.segments_of(lines)
    assert segs == [[0, 0, 17], [1, 0, 9]]
    assert chunking.text_from_segments(raw, segs) == "line one\nline two\nnext unit"


def _docx_units():
    return [
        {"seq": 0, "unit_type": "docx_paragraph", "raw_text": "Consent Form", "style": "Heading1", "block": 0},
        {"seq": 1, "unit_type": "docx_paragraph", "raw_text": "I agree to take part.", "style": None, "block": 1},
        {"seq": 2, "unit_type": "docx_paragraph", "raw_text": "I may withdraw at any time.", "style": None, "block": 2},
        {
            "seq": 3,
            "unit_type": "docx_table_cell",
            "raw_text": "Name",
            "table_index": 0,
            "row": 0,
            "col": 0,
            "block": 3,
        },
        {
            "seq": 4,
            "unit_type": "docx_table_cell",
            "raw_text": "Signature",
            "table_index": 0,
            "row": 0,
            "col": 1,
            "block": 3,
        },
    ]


def _build(units, max_tokens=512, counter=None):
    counter = counter or HashingEmbedder().count_tokens
    raw = {u["seq"]: u["raw_text"] for u in units}
    return chunking.build_passages(
        chunking.docx_blocks(units),
        raw,
        version_sha256="0" * 64,
        count_tokens=counter,
        max_tokens=max_tokens,
        paragraph_target_tokens=256,
        token_model="test",
        pipeline="p",
    ), raw


def test_docx_passages_are_verifiable_and_deterministic():
    ps, raw = _build(_docx_units())
    assert ps, "passages expected"
    for p in ps:
        assert chunking.text_from_segments(raw, p.segments) == p.text
        assert chunking.sha256_text(p.text) == p.text_sha256
    para = next(p for p in ps if "withdraw" in p.text)
    assert para.context == "Consent Form" and "Consent Form" not in para.text  # context is not verified text
    row = next(p for p in ps if p.kind == "form_table_row")
    assert "Name" in row.text and "Signature" in row.text
    again, _ = _build(_docx_units())
    assert [p.uid for p in ps] == [p.uid for p in again]


def test_long_text_is_split_never_truncated():
    long = " ".join(f"word{i}" for i in range(400))
    units = [{"seq": 0, "unit_type": "docx_paragraph", "raw_text": long, "style": None, "block": 0}]
    ps, raw = _build(units, max_tokens=64)
    children = [p for p in ps if p.parent_uid]
    assert children and all(p.token_count <= 64 for p in children if p.embed)
    covered = " ".join(p.text for p in children)
    assert covered.split() == long.split()  # every word kept, in order
    parent = [p for p in ps if p.parent_uid is None and not p.embed]
    assert parent and parent[0].text == long


# --- file-type guards --------------------------------------------------------------------------------------
def _zip(members: dict[str, bytes], compress=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compress) as z:
        for k, v in members.items():
            z.writestr(k, v)
    return buf.getvalue()


CT_DOCX = (
    b'<?xml version="1.0"?><Types><Override PartName="/word/document.xml" '
    b'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
)


def test_detect_accepts_minimal_pdf_and_docx():
    assert detect(b"%PDF-1.4\n...\n%%EOF\n", max_bytes=1000).kind == "pdf"
    assert detect(_zip({"[Content_Types].xml": CT_DOCX, "word/document.xml": b"<w/>"}), max_bytes=10**6).kind == "docx"


@pytest.mark.parametrize(
    "data,code",
    [
        (b"", "empty_file"),
        (b"%PDF-1.4 no end marker", "pdf_truncated"),
        (b"junk%PDF-1.4\n%%EOF", "pdf_prefix_junk"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", "legacy_ole"),
        (b"MZ\x90\x00 executable", "unsupported_type"),
        (b"PK\x03\x04 truncated zip", "malformed_zip"),
        (_zip({"a.txt": b"x"}), "not_docx"),
    ],
)
def test_detect_refuses(data, code):
    with pytest.raises(UnsupportedFile) as e:
        detect(data, max_bytes=10**6)
    assert e.value.code == code


def test_detect_refuses_macro_and_oversize_and_bomb():
    macro = _zip({"[Content_Types].xml": CT_DOCX, "word/document.xml": b"<w/>", "word/vbaProject.bin": b"x"})
    with pytest.raises(UnsupportedFile) as e:
        detect(macro, max_bytes=10**6)
    assert e.value.code == "macro_enabled"
    with pytest.raises(UnsupportedFile) as e:
        detect(b"%PDF-" + b"x" * 100 + b"%%EOF", max_bytes=50)
    assert e.value.code == "file_too_large"
    bomb = _zip({"[Content_Types].xml": CT_DOCX + b" " * 5_000_000, "word/document.xml": b"<w/>"})
    assert len(bomb) < 100_000  # highly compressible
    with pytest.raises(UnsupportedFile) as e:
        detect(bomb, max_bytes=10**6)
    assert e.value.code == "zip_bomb_suspected"
    many = _zip({"[Content_Types].xml": CT_DOCX, "word/document.xml": b"<w/>"} | {f"p/{i}": b"" for i in range(2001)})
    with pytest.raises(UnsupportedFile) as e:
        detect(many, max_bytes=10**7)
    assert e.value.code == "too_many_members"


# --- XLSX reader ---------------------------------------------------------------------------------------------
def _xlsx(tmp_path, sheet_xml: bytes, shared: bytes | None = None):
    ns = b'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    members = {
        "xl/workbook.xml": b"<workbook "
        + ns
        + b" "
        + rns
        + b'><sheets><sheet name="RTM" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": (
            b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            b'<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/worksheets/sheet1.xml": b"<worksheet " + ns + b"><sheetData>" + sheet_xml + b"</sheetData></worksheet>",
    }
    if shared is not None:
        members["xl/sharedStrings.xml"] = b"<sst " + ns + b">" + shared + b"</sst>"
    p = tmp_path / "t.xlsx"
    p.write_bytes(_zip(members))
    return p


def test_xlsx_places_cells_by_reference_and_reads_strings(tmp_path):
    sheet = (
        b'<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>Status</t></is></c></row>'
        b'<row r="2"><c r="A2" t="s"><v>1</v></c><c r="C2"><f>1+1</f><v>2</v></c></row>'
        b'<row r="3"></row>'
    )
    shared = b"<si><t>Req ID</t></si><si><r><t>REQ-</t></r><r><t>001</t></r></si>"
    wb = Workbook(_xlsx(tmp_path, sheet, shared))
    header, recs = wb.records("RTM")
    wb.close()
    assert header == ["Req ID", "", "Status"]
    assert recs == [{"Req ID": "REQ-001", "Status": "2"}]  # gap kept, cached formula value, no evaluation


def test_xlsx_refuses_dtd(tmp_path):
    bad = _xlsx(tmp_path, b"")
    data = zipfile.ZipFile(bad).read("xl/workbook.xml")
    with zipfile.ZipFile(bad) as z:
        others = {n: z.read(n) for n in z.namelist() if n != "xl/workbook.xml"}
    bad.write_bytes(_zip(others | {"xl/workbook.xml": b'<!DOCTYPE x [<!ENTITY e "boom">]>' + data}))
    with pytest.raises(Exception):  # noqa: B017 - defusedxml raises DTDForbidden
        Workbook(bad)


# --- requirement location parsing ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text,pages",
    [
        ("40", [40]),
        ("40-42", [40, 41, 42]),
        ("40 – 41", [40, 41]),
        ("42-40", [42]),
        ("1-90", [1]),
        ("n/a", []),
        (None, []),
    ],
)
def test_parse_pages(text, pages):
    assert links.parse_pages(text) == pages


def test_parse_markers_most_specific_first():
    m = links.parse_markers("Box 4.2; §4.6.3; §5")
    assert [x[0] for x in m] == ["Box 4.2", "4.6.3"]  # single-level '§5' is not a clause marker
    assert links.parse_markers(None) == []


# --- evidence matching ----------------------------------------------------------------------------------------
def test_find_quote_exact_normalised_and_missing():
    text = "The EC shall ensure that\nparticipants are informed — in writing."
    assert evidence.find_quote(text, "shall ensure that")[0] == "exact"
    fid, span = evidence.find_quote(text, "that participants are informed - in writing")
    assert fid == "normalised" and text[span[0] : span[1]].startswith("that\nparticipants")
    assert evidence.find_quote(text, "shall not ensure") == ("not_found", None)
    assert evidence.find_quote(text, "   ") == ("not_found", None)


def test_evidence_verdict_vocabulary():
    assert evidence.failed("x") == "Failed (x)"
    assert evidence.EVIDENCE_VERIFIED == "Evidence verified"
    assert evidence.NOT_VERIFIED_F5 == "not verified (F5)"


# --- policy: global scope and institutions_permitting --------------------------------------------------------
INST_A, INST_B = uuid.uuid4(), uuid.uuid4()
PERMS = {
    "ec_member": frozenset({"kb.source.read", "kb.institution.read"}),
    "knowledge_steward": frozenset({"kb.source.read", "kb.institution.read", "kb.institution.manage"}),
    "platform_knowledge_steward": frozenset({"kb.source.read", "kb.global.manage"}),
    "researcher": frozenset({"kb.source.read"}),
}
MFA = {k: k != "researcher" for k in PERMS}
SCOPE = {
    "kb.source.read": "global",
    "kb.institution.read": "global",
    "kb.global.manage": "platform",
    "kb.institution.manage": "institution",
}


def _ra(role, inst, *, until=None, status="active"):
    return RoleAssignmentView(uuid.uuid4(), role, inst, None, None, status, NOW - timedelta(days=1), until, None)


def _subj(*ras, mfa=True, institutions=(INST_A,), status="active"):
    return Subject(uuid.uuid4(), status, True, mfa, set(institutions), list(ras), [])


def _decide(s, perm, **kw):
    return policy.decide(
        s,
        perm,
        now=NOW,
        role_permissions=PERMS,
        role_requires_mfa=MFA,
        permission_scope=SCOPE,
        permission_confidential={k: False for k in SCOPE},
        **kw,
    )


def test_global_scope_needs_a_grant_but_no_institution():
    assert _decide(_subj(_ra("researcher", INST_A)), "kb.source.read").allowed
    assert not _decide(_subj(), "kb.source.read").allowed  # membership alone is not a grant
    assert _decide(_subj(_ra("ec_member", INST_A), mfa=False), "kb.source.read").reason == "mfa_required"
    assert not _decide(_subj(_ra("researcher", INST_A), status="suspended"), "kb.source.read").allowed
    expired = _ra("researcher", INST_A, until=NOW - timedelta(minutes=1))
    assert not _decide(_subj(expired), "kb.source.read").allowed


def test_platform_manage_requires_platform_scoped_grant():
    assert _decide(_subj(_ra("platform_knowledge_steward", None)), "kb.global.manage").allowed
    assert not _decide(_subj(_ra("knowledge_steward", INST_A)), "kb.global.manage").allowed


def test_institutions_permitting_filters_by_grant_membership_and_mfa():
    s = _subj(_ra("knowledge_steward", INST_A), _ra("ec_member", INST_B), institutions=(INST_A,))
    kw = dict(now=NOW, role_permissions=PERMS, role_requires_mfa=MFA)
    assert policy.institutions_permitting(s, "kb.institution.read", **kw) == {INST_A}  # B: not an active member
    assert policy.institutions_permitting(s, "kb.institution.manage", **kw) == {INST_A}
    s2 = _subj(_ra("researcher", INST_A))
    assert policy.institutions_permitting(s2, "kb.institution.read", **kw) == frozenset()
    s3 = _subj(_ra("knowledge_steward", INST_A), mfa=False)
    assert policy.institutions_permitting(s3, "kb.institution.read", **kw) == frozenset()


def test_embedding_config_key_changes_with_model_parameters():
    base = EmbeddingSpec("p", "r", "a" * 40, 384, True, "cls", 512, "q: ", "0" * 64)
    assert base.config_key != EmbeddingSpec("p", "r", "b" * 40, 384, True, "cls", 512, "q: ", "0" * 64).config_key
    assert base.config_key != EmbeddingSpec("p", "r", "a" * 40, 384, True, "cls", 512, "x: ", "0" * 64).config_key
    h = HashingEmbedder()
    with pytest.raises(ValueError):
        h.embed_documents(["w " * 600])
