"""Deterministic import of the SA-4b baseline into the knowledge base (no LLM involvement).

* Source registry: Source_Register (124 rows) + Source_Status_Current (authoritative baseline
  status) + Source_Status_History (append-only history).
* Core documents the RTM cites by title (NEG 2017) and acquired originals (Common Forms) are
  registered under clearly local source keys - never as invented SRC IDs.
* Requirements: RTM (all rows, verbatim ``raw``), Functional_Reqs + FR_Disposition + the
  implementation allocation, Source_Audit_Delta and Remaining_Blockers - each with its own
  record kind. Nothing is promoted to an enforceable rule.
Every import is recorded in ``kb_imports`` with the input file's SHA-256 and is idempotent.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.models import (
    SOURCE_STATUSES,
    KbDeltaRecord,
    KbDocument,
    KbDocumentVersion,
    KbFunctionalRequirement,
    KbImport,
    KbRequirement,
    KbSource,
    KbSourceStatusEvent,
)
from app.modules.knowledge.store import OriginalStore, sha256_file
from app.modules.knowledge.xlsx import Workbook

IMPORTER_VERSION = "baseline-import-1"
WORKBOOK = "02_Requirements/EthicLens_Master_Requirements_Baseline_SA-4b.xlsx"
DELTA_CSV = "02_Requirements/Source_Audit_Delta.csv"
BLOCKERS_CSV = "02_Requirements/Remaining_Blockers.csv"
ALLOCATION_CSV = "02_Requirements/EthicLens_Implementation_Allocation_v1.csv"
FORM_SOURCE_FILES = "03_Official_Sources/Common_Forms/Form_Source_Files_4C-2c-2.csv"
NEG_PDF = "03_Official_Sources/ICMR_National_Ethical_Guidelines latest.pdf"
SER_PDF = (
    "03_Official_Sources/"
    "ICMR - 2026 - Operational guidelines for single ethics review of multicentre research in India.pdf"
)

NEG_KEY = "local:ICMR-NEG-2017"
FORMS_KEY = "local:ICMR-COMMON-FORMS"

# RTM "Source document & version" text -> source key. Checked by hand against Source_Register
# titles (fuzzy matching was rejected: it mapped NEG 2017 to the Children's guideline).
# Order matters: first match wins. Texts citing several register rows stay unresolved.
TITLE_RULES: list[tuple[str, str | None]] = [
    ("ICMR National Ethical Guidelines for Biomedical and Health Research Involving Human Participants", NEG_KEY),
    ("ICMR National Ethical Guidelines for Biomedical Research Involving Children", "SRC-025"),
    ("ICMR-DBT National Guidelines for Stem Cell Research", "SRC-012"),
    ("ICMR Ethical Guidelines for Application of Artificial Intelligence", "SRC-006"),
    ("ICMR Frequently Asked Questions — Operational Guidelines for Single Ethics Review", "SRC-031"),
    ("ICMR Operational Guidelines for Single Ethics Review", "SRC-031"),
    ("CDSCO Good Clinical Practice Guidelines for Clinical Research in India (2001", "SRC-021"),
    ("ICMR Policy Statement for the Ethical Conduct of Controlled Human Infection", "SRC-007"),
    ("ICMR-DBT-CDSCO National Guidelines for Gene Therapy", "SRC-046"),
    ("ICMR Policy on Research Integrity and Publication Ethics", "SRC-026"),
    ("ICMR Joint Ethics Review for Multicentric Research v1.0", "SRC-008"),
    ("New Drugs and Clinical Trials Rules 2019 — amendment notifications", None),  # several gazette rows
    ("Supreme Court of India, Yash Charitable Trust", "SRC-072"),
    ("ICMR National Guidance for ECs reviewing biomedical and health research during COVID-19", "SRC-009"),
    ("ICMR Guidelines for Good Clinical Laboratory Practices (GCLP) 2021", "SRC-010"),
    ("New Drugs and Clinical Trials Rules 2019 — 'Relevant Sections", "SRC-005"),
    ("MoHFW/DHR notice M-11019/5/2026-CG", "SRC-045"),
    ("MoHFW–ICMR Guidelines for Ethical Use of Leftover", "SRC-028"),
    ("CDSCO (Central Licensing Authority) Ethics Committee Division notices", None),  # several notices
    ("DHR order T.11016/02/2023-HR", "SRC-013"),
    ("ICMR Guidance on Ethical Requirements for Laboratory Validation Testing", "SRC-027"),
    ("ICMR Evidence Based Status of Stem Cell Therapy", "SRC-080"),
    ("CDSCO DRAFT Indian GCP guideline V1", "SRC-096"),
    ("NMC (EMRB) advisory R-13014/28/2022-Ethics", "SRC-083"),
    ("ICMR Sample format — Approval letter for Single Ethics Review", "SRC-044"),
    ("ICMR Addendum: Ethical Requirements for Research in Integrative Medicine", "SRC-032"),
    ("DHR circular F.No. M-11021/11/2026-CG", "SRC-078"),
    ("ICMR Ethical Requirements for Systematic Review & Meta-analysis", "SRC-029"),
    ("MoHFW direction under s.33P D&C Act", "SRC-082"),
]
_SRC = re.compile(r"\bSRC-\d{3}\b")


def resolve_source_text(text: str) -> tuple[str | None, str]:
    """-> (source_key or None, resolution: explicit_id | title_rule | ambiguous | unresolved)."""
    t = text.strip()
    m = re.match(r"^(SRC-\d{3})\b", t)
    if m:
        return m.group(1), "explicit_id"
    for prefix, key in TITLE_RULES:
        if t.startswith(prefix):
            return (key, "title_rule") if key else (None, "ambiguous")
    ids = sorted(set(_SRC.findall(t)))
    if len(ids) == 1:
        return ids[0], "explicit_id"
    if len(ids) > 1:
        return None, "ambiguous"
    return None, "unresolved"


def authority_class_for(text: str) -> str:
    """Coarse classification of the register's own 'Legal / advisory status' wording (kept
    verbatim in ``authority_text``)."""
    t = (text or "").lower()
    if "court" in t or "judgment" in t:
        return "judicial"
    if "sample format" in t or "template" in t:
        return "form_or_template"
    if any(k in t for k in ("binding", "statute", "statutory", "act ", "rules", "gazette")):
        return "statutory"
    if any(k in t for k in ("cdsco", "regulat", "order", "circular", "notice", "direction")):
        return "regulatory"
    if "guideline" in t and "icmr" in t:
        return "national_guideline"
    if any(k in t for k in ("advis", "guidance", "faq", "policy")):
        return "advisory"
    return "unclassified"


def _record_kind(status: str) -> tuple[str, str | None, str | None]:
    s = status.strip()
    if s.lower().startswith("superseded"):
        return "superseded", None, s
    m = re.search(r"atomic child of ([A-Z0-9]{2,4}-\d{3}(?:\.\d{1,2})?)", s)
    if m:
        return "atomic_child", m.group(1), None
    if "— parent" in s:
        return "parent", None, None
    return "requirement", None, None


def obligation_type(status: str, legal_authority: str) -> str:
    s, la = status, legal_authority or ""
    if s.lower().startswith("superseded"):
        return "historical_superseded"
    if "platform-law requirement" in s:
        return "future_statutory_obligation" if re.search(r"(?i)not in force", la) else "platform_law_requirement"
    if "CURRENT professional-conduct obligation" in s:
        return "current_professional_obligation"
    if "CURRENT legal obligation" in s or "CURRENT statutory obligation" in s:
        return "current_statutory_obligation"
    if "PROPOSED ENGINEERING SAFEGUARD" in s:
        return "proposed_engineering_safeguard"
    if "INTERNAL PRODUCT-RELEASE CONTROL" in s:
        return "internal_release_control"
    if "RECOMMENDED safeguard" in s:
        return "recommended_guidance"
    return "source_derived_requirement"


def _v(x: str | None) -> str | None:
    x = (x or "").strip()
    return x or None


def _import_row(
    db: Session, dataset: str, path: Path, sheet: str | None, rows: int, summary: dict
) -> tuple[KbImport, bool]:
    sha = sha256_file(path)
    existing = db.execute(
        select(KbImport).where(
            KbImport.dataset == dataset, KbImport.source_sha256 == sha, KbImport.importer_version == IMPORTER_VERSION
        )
    ).scalar_one_or_none()
    if existing:
        return existing, False
    imp = KbImport(
        dataset=dataset,
        source_file=path.name,
        source_sha256=sha,
        sheet=sheet,
        importer_version=IMPORTER_VERSION,
        row_count=rows,
        summary=summary,
    )
    db.add(imp)
    db.flush()
    return imp, True


@dataclass
class BaselinePaths:
    references: Path
    acquired: Path

    def ref(self, rel: str) -> Path:
        return self.references / rel


# ------------------------------------------------------------------------- source registry


def import_source_registry(db: Session, paths: BaselinePaths) -> dict:
    wb_path = paths.ref(WORKBOOK)
    wb = Workbook(wb_path)
    _, register = wb.records("Source_Register")
    _, current = wb.records("Source_Status_Current")
    _, history = wb.records("Source_Status_History")
    imp, new = _import_row(
        db,
        "Source_Register+Status",
        wb_path,
        "Source_Register",
        len(register),
        {"current_rows": len(current), "history_rows": len(history)},
    )
    if not new:
        return {"imported": False, "sources": len(register)}
    status_col = next(c for c in current[0] if c.startswith("CURRENT STATUS"))
    cur_by = {r["Source ID"]: r for r in current}
    nonstandard = []
    by_key: dict[str, KbSource] = {}
    for r in register:
        sid = r["Source ID"].strip()
        c = cur_by.get(sid, {})
        st = (c.get(status_col) or "").strip()
        if st and st not in SOURCE_STATUSES:
            nonstandard.append((sid, st))
        src = KbSource(
            source_key=sid,
            register_id=sid,
            origin="source_register",
            title=r["Official title"],
            issuing_authority=_v(r.get("Issuing authority")),
            official_url=_v(r.get("Official URL / location")),
            publication_info=_v(r.get("Publication date")),
            effective_info=_v(r.get("Effective / commencement date")),
            jurisdiction=_v(r.get("Jurisdiction")),
            version_history=_v(r.get("Version & amendment history")),
            authority_class=authority_class_for(r.get("Legal / advisory status", "")),
            authority_text=_v(r.get("Legal / advisory status")),
            ext_group=_v(r.get("EXT group")),
            applicable_categories=_v(r.get("Applicable research categories")),
            applicability_conditions=_v(r.get("Applicability conditions & exceptions")),
            superseded_provisions=_v(r.get("Superseded provisions")),
            related_requirement_ids=_v(r.get("Related requirement IDs")),
            outstanding_questions=_v(r.get("Outstanding interpretation questions")),
            baseline_status=st if st in SOURCE_STATUSES else None,
            baseline_status_detail={k: v for k, v in c.items() if k not in ("Source ID",)},
            raw=r,
        )
        db.add(src)
        by_key[sid] = src
    db.flush()
    for h in history:
        s = by_key.get(h["Source ID"].strip())
        if s is None:
            continue
        db.add(
            KbSourceStatusEvent(
                source_id=s.id,
                origin="baseline:Source_Status_History",
                batch=_v(h.get("Batch")),
                access_result=_v(h.get("Access result (as recorded then)")),
                audit_status=_v(h.get("Audit status (as recorded then)")),
                detail={"import_id": str(imp.id)},
            )
        )
    for sid, s in by_key.items():
        c = cur_by.get(sid)
        if c:
            db.add(
                KbSourceStatusEvent(
                    source_id=s.id,
                    origin="baseline:Source_Status_Current",
                    batch=_v(c.get("As of")),
                    status=_v(c.get(status_col)),
                    access_result=_v(c.get("Access detail (current)")),
                    audit_status=_v(c.get("Audit detail (current)")),
                    detail={"import_id": str(imp.id)},
                )
            )
    # SRC-031's register title groups "+ FAQ + sample approval letter"; the letter is SRC-044.
    if "SRC-031" in by_key and "SRC-044" in by_key:
        db.flush()
        db.execute(
            KbSource.__table__.update()
            .where(KbSource.id == by_key["SRC-044"].id)
            .values(
                parent_id=by_key["SRC-031"].id,
                notes="Parent association from the SRC-031 register title ('+ FAQ + sample approval letter').",
            )
        )
    db.flush()
    return {
        "imported": True,
        "sources": len(register),
        "history_events": len(history),
        "nonstandard_status": nonstandard,
    }


def _ensure_source(db: Session, key: str, **kw) -> KbSource:
    s = db.execute(select(KbSource).where(KbSource.source_key == key)).scalar_one_or_none()
    if s is None:
        s = KbSource(source_key=key, **kw)
        db.add(s)
        db.flush()
    return s


def _ensure_document(db: Session, source: KbSource, key: str, **kw) -> KbDocument:
    d = db.execute(select(KbDocument).where(KbDocument.document_key == key)).scalar_one_or_none()
    if d is None:
        d = KbDocument(source_id=source.id, institution_id=source.institution_id, document_key=key, **kw)
        db.add(d)
        db.flush()
    return d


def register_version(
    db: Session,
    store: OriginalStore,
    document: KbDocument,
    file_path: Path,
    *,
    media_type: str,
    version_label: str,
    original_filename: str,
    retrieved_at: datetime | None,
    retrieval_url: str | None,
    retrieval_method: str,
    acquisition_record: dict,
    publication_info: str | None = None,
    effective_info: str | None = None,
    historical_sha256: str | None = None,
    lifecycle_status: str = "current",
    expected_sha256: str | None = None,
) -> tuple[KbDocumentVersion, bool]:
    data = Path(file_path).read_bytes()
    sha = store.put(data, expected_sha256=expected_sha256)
    v = db.execute(
        select(KbDocumentVersion).where(KbDocumentVersion.document_id == document.id, KbDocumentVersion.sha256 == sha)
    ).scalar_one_or_none()
    if v is not None:
        return v, False  # duplicate ingestion of identical bytes: reuse, never duplicate
    v = KbDocumentVersion(
        document_id=document.id,
        institution_id=document.institution_id,
        version_label=version_label,
        sha256=sha,
        byte_size=len(data),
        media_type=media_type,
        original_filename=original_filename,
        retrieved_at=retrieved_at,
        retrieval_url=retrieval_url,
        retrieval_method=retrieval_method,
        acquisition_record=acquisition_record,
        publication_info=publication_info,
        effective_info=effective_info,
        lifecycle_status=lifecycle_status,
        historical_sha256=historical_sha256,
        historical_sha256_match=(historical_sha256 == sha) if historical_sha256 else None,
    )
    db.add(v)
    db.flush()
    return v, True


def register_core_documents(db: Session, paths: BaselinePaths, store: OriginalStore) -> dict:
    """Register the starter-package guideline PDFs and the acquired Common Forms originals."""
    out: dict = {"versions_created": 0, "documents": 0, "not_acquired": []}
    sums = {}
    sums_file = paths.references / "SHA256SUMS.txt"
    if sums_file.is_file():
        for line in sums_file.read_text().splitlines():
            if "  " in line:
                h, name = line.split("  ", 1)
                sums[name.strip()] = h.strip()

    neg = _ensure_source(
        db,
        NEG_KEY,
        origin="core_local",
        authority_class="national_guideline",
        title="ICMR National Ethical Guidelines for Biomedical and Health Research Involving Human Participants, 2017",
        issuing_authority="Indian Council of Medical Research (ICMR)",
        publication_info="2017 (published October 2017, per RTM)",
        effective_info="Not established in the baseline register",
        jurisdiction="India",
        authority_text="ICMR NEG 2017 (national ethical guideline); RTM: 'Given force for biomedical & health research "
        "by NDCT Rule 16 (NDC-003) — legal effect to be confirmed (CV-17)'",
        notes="Core baseline source. Not a Source_Register row: the RTM cites it by title. Page-level extraction "
        "history is in the workbook Source_Coverage sheet.",
    )
    neg_doc = _ensure_document(
        db,
        neg,
        f"{NEG_KEY}:pdf",
        title=neg.title,
        representation="pdf",
        acquisition_status="acquired",
        historical_ref="Starter package 03_Official_Sources",
    )
    out["documents"] += 1
    p = paths.ref(NEG_PDF)
    v, created = register_version(
        db,
        store,
        neg_doc,
        p,
        media_type="application/pdf",
        version_label="2017 (PDF as supplied)",
        original_filename=p.name,
        retrieved_at=None,
        retrieval_url=None,
        retrieval_method="Starter-package reference file (EthicLens-References, read-only)",
        acquisition_record={"package_sha256": sums.get(NEG_PDF), "path": NEG_PDF},
        publication_info="2017",
        expected_sha256=sums.get(NEG_PDF),
    )
    out["versions_created"] += created

    ser = db.execute(select(KbSource).where(KbSource.source_key == "SRC-031")).scalar_one()
    ser_doc = _ensure_document(
        db,
        ser,
        "SRC-031:operational-guidelines-2026:pdf",
        title="ICMR Operational Guidelines for Single Ethics Review of Multicentre Research in India, 2026 (main text)",
        representation="pdf",
        acquisition_status="acquired",
        historical_ref="SRC-031 groups the guideline, its FAQ and the sample approval letter (SRC-044)",
    )
    out["documents"] += 1
    p = paths.ref(SER_PDF)
    v, created = register_version(
        db,
        store,
        ser_doc,
        p,
        media_type="application/pdf",
        version_label="2026 (PDF as supplied)",
        original_filename=p.name,
        retrieved_at=None,
        retrieval_url=None,
        retrieval_method="Starter-package reference file (EthicLens-References, read-only)",
        acquisition_record={"package_sha256": sums.get(SER_PDF), "path": SER_PDF},
        publication_info="2026",
        expected_sha256=sums.get(SER_PDF),
    )
    out["versions_created"] += created
    _ensure_document(
        db,
        ser,
        "SRC-031:faq:pdf",
        title="ICMR FAQ — Operational Guidelines for Single Ethics Review (SRC-031 FAQ)",
        representation="pdf",
        acquisition_status="metadata_only",
        acquisition_note="Register records access (15 pp.) but the original file is not in the starter package and was "
        "not acquired in F3 (outside the mandatory core collection).",
    )

    forms = _ensure_source(
        db,
        FORMS_KEY,
        origin="acquired_local",
        authority_class="form_or_template",
        title="ICMR Common Forms for Ethics Committee (Initial Review and Annexures 1–15)",
        issuing_authority="ICMR (published on the ICMR Bioethics portal ethics.ncdirindia.org)",
        official_url="https://ethics.ncdirindia.org/Common_forms_for_Ethics_Committee.aspx",
        jurisdiction="India",
        publication_info="Portal files carry Word footer 'Version 2.0' (historical register: Word modified 03-04-2019)",
        authority_text="Common forms (templates); not a statutory instrument",
        notes="Not a Source_Register row: tracked by the Form_Source_Files register (FSF-01..32).",
    )
    acq_dir = paths.acquired / "common_forms"
    manifests = sorted(acq_dir.glob("*/ACQUISITION_MANIFEST.json"))
    fsf_rows = {}
    fsf_path = paths.ref(FORM_SOURCE_FILES)
    if fsf_path.is_file():
        with fsf_path.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                fsf_rows[r["File ID"]] = r
    for mpath in manifests:
        recs = json.loads(mpath.read_text())
        bundle = mpath.parent / "ACQUISITION_MANIFEST_bundles.json"
        if bundle.is_file():
            recs += json.loads(bundle.read_text())
        for rec in recs:
            if rec.get("outcome") != "downloaded":
                continue
            fid = rec.get("historical_file_id")
            fmt = "docx" if rec["stored_as"].endswith(".docx") else "pdf"
            if fid:
                h = fsf_rows.get(fid, {})
                key, title, form_key = fid, f"{rec['form']} ({rec['format']})", rec.get("form_key")
                hist = h.get("SHA-256") or rec.get("historical_sha256")
            else:
                key = f"{FORMS_KEY}:bundle:{rec['button']}"
                title = f"Common Forms — all forms bundle ({fmt.upper()}) from portal button {rec['button']}"
                form_key, hist = None, None
            doc = _ensure_document(
                db,
                forms,
                key,
                title=title,
                form_key=form_key,
                representation=fmt,
                acquisition_status="acquired",
                official_url=forms.official_url,
                historical_ref=f"Form_Source_Files {fid}" if fid else "Not in the historical register",
            )
            out["documents"] += 1
            v, created = register_version(
                db,
                store,
                doc,
                mpath.parent / rec["stored_as"],
                media_type="application/pdf"
                if fmt == "pdf"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                version_label="Portal file retrieved " + rec["retrieved_at"][:10],
                original_filename=rec["stored_as"],
                retrieved_at=datetime.fromisoformat(rec["retrieved_at"]),
                retrieval_url=rec["url"],
                retrieval_method=f"Official portal download control {rec['control']} (no Content-Disposition filename)",
                acquisition_record={
                    k: rec.get(k)
                    for k in ("button", "http_status", "content_type", "bytes", "sha256", "server_supplied_filename")
                },
                historical_sha256=hist,
                expected_sha256=rec["sha256"],
            )
            out["versions_created"] += created
    _ensure_document(
        db,
        forms,
        f"{FORMS_KEY}:icmr-combined-pdf",
        title="ICMR-hosted Common_Forms.pdf (linked from the portal)",
        representation="pdf",
        acquisition_status="inaccessible",
        official_url="https://main.icmr.nic.in/sites/default/files/guidelines/Common_Forms.pdf",
        acquisition_note="2026-12-09: DNS resolution failure for main.icmr.nic.in (two attempts). Not substituted.",
    )
    out["not_acquired"].append("main.icmr.nic.in Common_Forms.pdf (DNS failure)")
    db.flush()
    return out


# ---------------------------------------------------------------------------- requirements


def import_requirements(db: Session, paths: BaselinePaths) -> dict:
    wb_path = paths.ref(WORKBOOK)
    wb = Workbook(wb_path)
    header, rtm = wb.records("RTM")
    keys = {s.source_key: s.id for s in db.execute(select(KbSource)).scalars()}
    prepared = []
    res_counts: dict[str, int] = {}
    for i, r in enumerate(rtm, start=2):
        key, how = resolve_source_text(r["Source document & version"])
        sid = keys.get(key) if key else None
        if key and sid is None:
            how = "unresolved"
        res_counts[how] = res_counts.get(how, 0) + 1
        prepared.append((i, r, sid, how))
    imp, new = _import_row(db, "RTM", wb_path, "RTM", len(rtm), {"columns": header, "source_resolution": res_counts})
    summary: dict = {"rtm_rows": len(rtm), "source_resolution": res_counts}
    if new:
        for i, r, sid, how in prepared:
            kind, parent, sup = _record_kind(r["Status"])
            db.add(
                KbRequirement(
                    import_id=imp.id,
                    row_number=i,
                    req_id=r["Req ID"].strip(),
                    status_text=r["Status"],
                    record_kind=kind,
                    obligation_type=obligation_type(r["Status"], r.get("Legal / regulatory authority", "")),
                    parent_req_id=parent,
                    superseded_by_text=sup,
                    source_document_text=r["Source document & version"],
                    source_id=sid,
                    source_resolution=how,
                    clause_ref=_v(r.get("Clause / table / box / form ref")),
                    printed_page=_v(r.get("Printed page")),
                    pdf_page=_v(r.get("PDF page")),
                    statement=r.get("Requirement statement (paraphrased from source)", ""),
                    modal_verb=_v(r.get("Source modal verb")),
                    classification=_v(r.get("Classification")),
                    normative_strength=_v(r.get("Normative strength (Batch 3)")),
                    applicability=_v(r.get("Applicability conditions")),
                    exceptions=_v(r.get("Exceptions")),
                    responsible=_v(r.get("Responsible stakeholder")),
                    authorising_authority=_v(r.get("Authorising authority")),
                    legal_authority=_v(r.get("Legal / regulatory authority")),
                    external_dependency=_v(r.get("External dependency (EXT IDs)")),
                    enforcement_level=_v(r.get("Enforcement level [PROPOSED]")),
                    open_questions=_v(r.get("Open questions / dependencies")),
                    related_ids=_v(r.get("Related requirement IDs")),
                    added_in=_v(r.get("Added in")),
                    state_extraction=_v(r.get("State: extraction")),
                    state_interpretation=_v(r.get("State: interpretation")),
                    state_expert_validation=_v(r.get("State: expert validation")),
                    state_implementation=_v(r.get("State: implementation")),
                    state_testing=_v(r.get("State: testing")),
                    state_activation=_v(r.get("State: activation")),
                    raw=r,
                )
            )
        db.flush()
    rtm_ids = {x for (x,) in db.execute(select(KbRequirement.req_id).where(KbRequirement.import_id == imp.id))}

    # functional (proposed implementation) requirements
    _, frs = wb.records("Functional_Reqs")
    _, disp = wb.records("FR_Disposition")
    alloc_path = paths.ref(ALLOCATION_CSV)
    with alloc_path.open(encoding="utf-8-sig") as f:
        alloc = list(csv.DictReader(f))
    alloc_by = {r["ID"]: r for r in alloc}
    imp_fr, new_fr = _import_row(
        db,
        "Functional_Reqs+FR_Disposition",
        wb_path,
        "Functional_Reqs",
        len(frs),
        {"allocation_file": alloc_path.name, "allocation_rows": len(alloc)},
    )
    if new_fr:
        disp_by = {r["FR ID"]: r for r in disp}
        for r in frs:
            fid = r["FR ID"].strip()
            d = disp_by.get(fid, {})
            a = alloc_by.get(fid, {})
            db.add(
                KbFunctionalRequirement(
                    import_id=imp_fr.id,
                    fr_id=fid,
                    area=_v(r.get("Area")),
                    requirement=r.get("Functional requirement [PROPOSED]", ""),
                    basis=_v(r.get("Official basis (requirement IDs) — or 'institutional need'")),
                    basis_type=_v(r.get("Basis type")),
                    acceptance=_v(r.get("Acceptance criterion (measurable)")),
                    status_latest=_v(r.get("Status (latest)")),
                    disposition=_v(d.get("Disposition")),
                    implementation_status=_v(d.get("Status")),
                    allocation=_v(a.get("First integration target")),
                    external_dependencies=_v(
                        r.get("External dependencies (derived from linked requirements, 4C-2c-1)")
                    ),
                    raw={"functional_reqs": r, "fr_disposition": d, "allocation": a},
                )
            )
    # provisional deltas + blockers
    delta_path = paths.ref(DELTA_CSV)
    with delta_path.open(encoding="utf-8-sig") as f:
        deltas = list(csv.DictReader(f))
    imp_d, new_d = _import_row(db, "Source_Audit_Delta", delta_path, None, len(deltas), {})
    recon = {"new_provisional": 0, "source_update_proposed": 0, "already_in_baseline": 0, "allocation_matched": 0}
    if new_d:
        keys = {s.source_key: s for s in db.execute(select(KbSource)).scalars()}
        for r in deltas:
            rid, op = r["Delta ID"].strip(), r["Operation"].strip()
            refs = sorted(
                set(
                    re.findall(
                        r"\b[A-Z]{2,4}[0-9]?-\d{3}(?:\.\d{1,2})?\b", r.get("Existing requirement references", "")
                    )
                )
            )
            resolved = {x: (x in rtm_ids) for x in refs}
            src_m = re.match(r"(SRC-\d{3})", r.get("Source ID", ""))
            src = keys.get(src_m.group(1)) if src_m else None
            if op == "UPDATE":
                rec = "source_update_proposed"
                if src is not None:
                    db.add(
                        KbSourceStatusEvent(
                            source_id=src.id,
                            origin="delta:Source_Audit_Delta (proposed, NOT applied)",
                            batch=_v(r.get("Increment")),
                            status=None,
                            access_result=_v(r.get("Source evidence (paraphrased)")),
                            audit_status=_v(r.get("Verification status")),
                            detail={"delta_id": rid, "import_id": str(imp_d.id)},
                        )
                    )
            elif rid in rtm_ids:
                rec = "already_in_baseline"
            else:
                rec = "new_provisional"
            recon[rec] += 1
            if rid in alloc_by:
                recon["allocation_matched"] += 1
            db.add(
                KbDeltaRecord(
                    import_id=imp_d.id,
                    dataset="Source_Audit_Delta",
                    record_id=rid,
                    operation=op,
                    source_ref=_v(r.get("Source ID")),
                    source_id=src.id if src else None,
                    summary=_v(r.get("Applicable obligation")) or _v(r.get("Source evidence (paraphrased)")),
                    existing_refs=_v(r.get("Existing requirement references")),
                    existing_refs_resolved=resolved,
                    verification_status=_v(r.get("Verification status")),
                    reconciliation=rec,
                    raw=r,
                )
            )
    blk_path = paths.ref(BLOCKERS_CSV)
    with blk_path.open(encoding="utf-8-sig") as f:
        blockers = list(csv.DictReader(f))
    imp_b, new_b = _import_row(db, "Remaining_Blockers", blk_path, None, len(blockers), {})
    if new_b:
        for r in blockers:
            db.add(
                KbDeltaRecord(
                    import_id=imp_b.id,
                    dataset="Remaining_Blockers",
                    record_id=r["Blocker ID"].strip(),
                    operation="BLOCKER",
                    source_ref=_v(r.get("Instrument / source")),
                    summary=_v(r.get("Issue")),
                    existing_refs=_v(r.get("Affected delta / existing IDs")),
                    verification_status=_v(r.get("Next step")),
                    reconciliation="blocker_open",
                    raw=r,
                )
            )
    db.flush()
    summary.update(
        functional_requirements=len(frs),
        deltas=len(deltas),
        delta_reconciliation=recon,
        blockers=len(blockers),
        imported={"rtm": new, "functional": new_fr, "delta": new_d, "blockers": new_b},
    )
    return summary
