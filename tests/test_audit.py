"""The document audit pass (#40): missing references, comparisons, expiries as findings, quote checks. No network."""

import json

from fakes import FakeOpenAI

import llm
from audit import build
from ingestion import config


def chunk(file, text, number=None, doc_type="procedure", section=None):
    return {"file": file, "text": text, "document_number": number, "doc_type": doc_type, "page": 1, "sheet": None,
            "section": section, "revision": "A", "title": file}  # fmt: skip


CREW = "Step 3: supervisor applies the crew lock. See IVH-HSE-PRO-002."
SMP = "SWMS register\nIVH-HSE-SWMS-002 Hydraulic isolation\nIVH-HSE-SWMS-003 Confined space"
DOCS = {
    "SMP.docx": [chunk("SMP.docx", SMP, "IVH-HSE-PLN-001", "plan")],
    "SWMS-002.docx": [chunk("SWMS-002.docx", CREW, "IVH-HSE-SWMS-002", "swms")],
    "Isolation.docx": [chunk("Isolation.docx", "Every person applies their own lock.", "IVH-HSE-PRO-002")],
    "Matrix.xlsx": [chunk("Matrix.xlsx", "Confined space | IVH-HSE-SWMS-003", "IVH-HSE-REG-001", "register")],
}


def test_a_cited_document_number_missing_from_the_pack_is_one_finding_with_every_place():
    [f] = build.missing_references(DOCS)
    assert (f["check"], f["status"], f["category"]) == ("reference", "Missing", "Safe work method statements")
    assert "IVH-HSE-SWMS-003" in f["reason"] and f["quote_verified"]
    assert {f["file"], *(r["file"] for r in f["related"])} == {"SMP.docx", "Matrix.xlsx"}


def test_swms_are_compared_with_the_procedures_they_cite():
    assert build.comparison_pairs(DOCS) == [("SWMS-002.docx", "Isolation.docx")]


def test_procedures_are_compared_with_the_records_of_forms_they_cite():
    docs = DOCS | {
        "Prestart.docx": [chunk("Prestart.docx", "Daily pre-start on IVH-HSE-FRM-002.", "IVH-HSE-PRO-008")],
        "prestarts.pdf": [chunk("prestarts.pdf", "Week ending 30/10/2026", "IVH-HSE-FRM-002", "record")],
    }
    assert build.records_pairs(docs) == [("Prestart.docx", "prestarts.pdf")]
    assert build.comparison_pairs(docs) == [("SWMS-002.docx", "Isolation.docx")], "a procedure isn't a SWMS"


def test_quotes_are_checked_and_located():
    found = build.place("SWMS-002.docx", DOCS["SWMS-002.docx"], "supervisor applies the  crew lock")
    assert found["quote_verified"] and found["document_number"] == "IVH-HSE-SWMS-002"
    assert not build.place("SWMS-002.docx", DOCS["SWMS-002.docx"], "every person locks on")["quote_verified"]


def test_only_expired_unreplaced_items_become_findings_with_a_category():
    def item(**kw):
        base = {
            "what": "First aid HLTAID011",
            "holder": "Josh Albrecht (W03)",
            "kind": "training",
            "date_type": "expires",
            "due": "2026-11-12",
            "status": "expired",
            "replaced_by": None,
            "quote": "W03 | 12/11/2026",
            "file": "Matrix.xlsx",
            "derived": False,
            "rule": None,
        }
        return base | kw

    register = {
        "items": [
            item(),
            item(what="Working at heights", replaced_by="2029-01-01"),
            item(what="Motor Vehicle Insurance", kind="insurance", status="expiring"),
            item(what="Solvent", kind="sds", date_type="due", holder="IVH"),
            item(
                what="Annual inspection",
                kind="inspection",
                date_type="due",
                due="2026-05-20",
                holder="Crane",
                claimed_by={"due": "2027-05-20", "file": "plant register.xlsx"},
            ),
        ]
    }
    findings = build.expiry_findings(register)
    assert [(f["category"], f["status"]) for f in findings] == [
        ("First aid", "Expired"),
        ("Hazardous chemicals", "Expired"),
        (build.expiry_category({"kind": "inspection", "what": "Annual inspection"}), "Expired"),
    ]
    assert "expired on 12/11/2026" in findings[0]["reason"]
    assert findings[1]["reason"].startswith("The safety data sheet review for Solvent was due on")
    assert "plant register.xlsx gives a later date (20/05/2027), but no newer certificate" in findings[2]["reason"]


def test_insurance_categories_follow_the_policy():
    def category(what):
        return build.expiry_category({"kind": "insurance", "what": what})

    assert category("Motor Vehicle and Mobile Plant") == "Insurance – motor vehicle and plant"
    assert category("WorkCover") == "Insurance – workers' compensation"
    assert category("Public and Products Liability") == "Insurance – public liability"


def test_a_document_audit_keeps_the_models_findings_with_their_place():
    reply = {"findings": [{"check": "review", "category": "Emergency preparedness", "status": "Partial",
                           "reason": "Review overdue.", "quote": "Every person applies"}]}  # fmt: skip
    fake = FakeOpenAI(reply=json.dumps(reply))
    chat = llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None)
    [f], _ = build.audit_document(
        chat, "Isolation.docx", DOCS["Isolation.docx"], __import__("datetime").date(2027, 2, 1)
    )
    assert (f["source"], f["check"], f["quote_verified"]) == ("document", "review", True)
    call = fake.chat.completions.calls[0]
    assert "01 February 2027" in call["messages"][0]["content"] and "SAMPLE" in call["messages"][0]["content"]
    assert call["response_format"]["json_schema"]["strict"] is True


def test_numbering_puts_expiries_and_references_first():
    found = [{"source": s, "file": "f", "page": 1} for s in ("document", "comparison", "reference", "expiry")]
    assert [(f["id"], f["source"]) for f in build.number(found)] == [
        ("P-001", "expiry"),
        ("P-002", "reference"),
        ("P-003", "comparison"),
        ("P-004", "document"),
    ]


def test_refresh_expiries_redoes_only_the_expiry_findings(tmp_path):
    def finding(source, file, reason="x"):
        return {"source": source, "check": source, "file": file, "page": 1, "reason": reason, "quote_verified": True}

    saved = tmp_path / "findings.json"
    old = build.number([finding("expiry", "old.pdf"), finding("document", "a.docx"), finding("comparison", "b.docx")])
    saved.write_text(json.dumps({"findings": old, "summary": {}}))
    register = tmp_path / "register.json"
    crane = {
        "what": "Annual inspection", "holder": "Crane", "kind": "inspection", "date_type": "due", "due": "2026-05-20",
        "status": "expired", "replaced_by": None, "quote": "q", "file": "crane.pdf", "derived": False, "rule": None,
        "claimed_by": {"due": "2027-05-20", "file": "plant register.xlsx"},
    }  # fmt: skip
    register.write_text(json.dumps({"items": [crane]}))
    out = build.refresh_expiries(saved, register)
    assert [(f["id"], f["source"], f["file"]) for f in out["findings"]] == [
        ("P-001", "expiry", "crane.pdf"),
        ("P-002", "comparison", "b.docx"),
        ("P-003", "document", "a.docx"),
    ]
    assert out["summary"]["by_source"]["expiry"] == 1
    assert json.loads(saved.read_text())["expiries_refreshed_at"]
