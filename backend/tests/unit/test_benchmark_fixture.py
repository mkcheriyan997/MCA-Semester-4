"""The F3 retrieval benchmark fixture is well-formed and covers every required topic (F3 §14)."""

import json
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[3] / "benchmarks" / "retrieval" / "questions.json"
TOPICS = {
    "informed_consent",
    "consent_waiver",
    "risk_classification",
    "vulnerable_and_children",
    "confidentiality",
    "retrospective_records",
    "biological_materials_and_teeth",
    "questionnaire_research",
    "prospective_intervention",
    "ec_responsibilities",
    "multicentre",
    "forms_tables_appendices_footnotes",
    "superseded_or_unverified",
    "no_evidence",
}


def test_fixture_shape_and_coverage():
    qs = json.loads(FIXTURE.read_text())["questions"]
    assert len(qs) >= 30
    assert len({q["id"] for q in qs}) == len(qs)
    assert {q["topic"] for q in qs} == TOPICS
    for q in qs:
        assert q["question"].strip().endswith("?")
        if q["expected"]:
            assert all(e["document_key"] and len(e["quote"]) >= 10 for e in q["expected"])
        else:
            assert q["category"] in ("no_evidence", "coverage_gap")
    assert sum(1 for q in qs if q.get("category") == "no_evidence") >= 4
