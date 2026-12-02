"""The expiry register (#19): every date is checked against the document, and nothing is invented. No network."""

import datetime as dt
import json

import expiry_register
from fakes import FakeOpenAI

import llm
from expiries import build
from ingestion import config

MATRIX = """ID | Name | Working at heights | First aid HLTAID011
W03 | Josh Albrecht | 15/06/2027 | 12/11/2026
W06 | Craig Mulholland | 15/06/2027 | —"""
CERT = "Period of insurance | 4:00 pm 18/01/2026 to 4:00 pm 18/01/2027"
CHECK = dt.date(2027, 2, 1)


def chunk(text, file="Training Matrix 2026 (current).xlsx", sheet="Matrix"):
    return {"file": file, "text": text, "page": 1, "sheet": sheet, "section": None, "document_number": "REG-001"}


def item(**kw):
    base = {
        "what": "First aid HLTAID011",
        "holder": "Josh Albrecht (W03)",
        "kind": "training",
        "date_type": "expires",
        "date": "2026-11-12",
        "quote": "W03 | Josh Albrecht | 15/06/2027 | 12/11/2026",
        "column": "First aid HLTAID011",
        "file": "Training Matrix 2026 (current).xlsx",
    }
    return base | kw


def test_a_date_must_be_in_the_quote_and_the_quote_in_the_document():
    chunks = [chunk(MATRIX)]
    ok, why = build.check(item(), chunks)
    assert why is None and ok["sheet"] == "Matrix"
    assert build.check(item(date="2026-11-13"), chunks) == (None, "date not in the quote")
    assert build.check(item(quote="W03 | Josh Albrecht | 12/11/2026"), chunks) == (None, "quote not in the document")


def test_a_table_date_must_sit_under_the_named_column():
    chunks = [chunk(MATRIX)]
    wrong = item(what="Working at heights", column="Working at heights")  # 12/11/2026 is under First aid
    assert build.check(wrong, chunks) == (None, "date not under that column")
    right = item(what="Working at heights", column="Working at heights", date="2027-06-15")
    assert build.check(right, chunks)[1] is None


def test_prose_dates_need_no_column():
    chunks = [chunk(CERT, file="COC.pdf", sheet=None)]
    cover = item(what="Public liability", holder="IVH", kind="insurance", date="2027-01-18", quote=CERT, column="")
    assert build.check(cover, chunks)[1] is None


def test_status_against_the_check_date():
    assert build.status("2027-01-31", CHECK, 60) == "expired"
    assert build.status("2027-02-01", CHECK, 60) == "expiring", "due on the check date is not yet expired"
    assert build.status("2027-04-01", CHECK, 60) == "expiring", "59 days out (D11)"
    assert build.status("2027-04-03", CHECK, 60) == "current"


def test_an_sds_issue_date_gives_a_derived_review_date():
    sds = item(kind="sds", date_type="issued", date="2021-11-15")
    assert build.due_date(sds) == ("2026-11-15", True)
    assert build.plus_years(dt.date(2024, 2, 29), 5) == dt.date(2029, 2, 28)
    assert build.due_date(item()) == ("2026-11-12", False)


def test_repeats_merge_and_printed_dates_win_over_derived_ones():
    printed = item(kind="sds", what="Solvent", holder="IVH", date_type="due", date="2026-11-15", file="chem.xlsx")
    derived = printed | {"date_type": "issued", "date": "2021-11-15"}
    cert = item(kind="inspection", what="Annual inspection", holder="Crane SAMPLE-VLC-0091 (PL-11)", date="2026-05-20",
                file="crane.pdf")  # fmt: skip
    photo = cert | {"what": "Next annual inspection", "holder": "Crane SAMPLE-VLC-0091", "file": "IMG_1.jpg"}
    out = build.finish([derived, printed, cert, photo], CHECK, 60)
    assert len(out) == 2
    sds = next(i for i in out if i["kind"] == "sds")
    assert not sds["derived"] and sds["rule"] is None
    crane = next(i for i in out if i["kind"] == "inspection")
    assert [s["file"] for s in crane["sources"]] == ["crane.pdf", "IMG_1.jpg"]
    assert build.finish([photo, cert], CHECK, 60)[0]["file"] == "crane.pdf", "the document, not the photo of it"


def test_two_tickets_with_the_same_date_for_one_person_stay_separate():
    a = item(what="Confined space entry", date="2027-08-29")
    b = item(what="Gas test atmospheres", date="2027-08-29")
    assert len(build.finish([a, b], CHECK, 60)) == 2


TYPES = {
    "Training Matrix 2026 (current).xlsx": "register",
    "plant register.xlsx": "register",
    "First aid certs.pdf": "training certificate",
    "First aid certs 2026.pdf": "training certificate",
    "crane.pdf": "inspection report",
}


def test_an_expired_ticket_with_a_later_current_one_is_replaced():
    old = item(date="2026-11-12", file="First aid certs.pdf")
    new = item(date="2029-11-12", file="First aid certs 2026.pdf")
    out = build.finish([old, new], CHECK, 60, TYPES)
    assert next(i for i in out if i["due"] == "2026-11-12")["replaced_by"] == "2029-11-12"
    assert build.summarise(out, [])["expired_not_replaced"] == 0


def test_a_register_entry_renews_another_register_entry():
    old = item(date="2026-11-12")
    new = item(date="2029-11-12", quote="W03 | Josh Albrecht | 12/11/2029")
    out = build.finish([old, new], CHECK, 60, TYPES)
    assert next(i for i in out if i["due"] == "2026-11-12")["replaced_by"] == "2029-11-12"


def test_a_register_alone_cant_renew_an_expired_certificate():
    """D12: the certificate's next inspection was due 20/05/2026; the plant register claims one was done (#43)."""
    cert = item(kind="inspection", what="Annual inspection", holder="Vehicle loading crane SAMPLE-VLC-0091",
                date_type="due", date="2026-05-20", file="crane.pdf")  # fmt: skip
    claim = cert | {"holder": "PL-11 vehicle loading crane (SAMPLE-VLC-0091)", "date": "2027-05-20",
                    "file": "plant register.xlsx"}  # fmt: skip
    out = build.finish([cert, claim], CHECK, 60, TYPES)
    expired = next(i for i in out if i["due"] == "2026-05-20")
    assert expired["replaced_by"] is None
    assert expired["claimed_by"] == {"due": "2027-05-20", "file": "plant register.xlsx"}
    assert build.summarise(out, [])["expired_not_replaced"] == 1
    newer = cert | {"date": "2027-05-20", "file": "crane 2026.pdf"}  # a newer certificate does renew it
    out = build.finish([cert, claim, newer], CHECK, 60, TYPES | {"crane 2026.pdf": "inspection report"})
    expired = next(i for i in out if i["due"] == "2026-05-20")
    assert expired["replaced_by"] == "2027-05-20" and expired["claimed_by"] is None


def test_relink_applies_the_rules_to_a_saved_register_without_model_calls(tmp_path):
    cert = item(kind="inspection", what="Annual inspection", holder="Crane SAMPLE-VLC-0091", date_type="due",
                date="2026-05-20", file="crane.pdf")  # fmt: skip
    claim = cert | {"holder": "PL-11 crane (SAMPLE-VLC-0091)", "date": "2027-05-20", "file": "plant register.xlsx"}
    items = build.finish([cert, claim], CHECK, 60)  # no document types: as an older register was built
    assert next(i for i in items if i["due"] == "2026-05-20")["replaced_by"] == "2027-05-20"
    saved = tmp_path / "register.json"
    saved.write_text(json.dumps({"items": items, "dropped": [], "summary": {}}))
    chunks = tmp_path / "chunks.jsonl"
    chunks.write_text("\n".join(json.dumps({"file": f, "doc_type": t, "superseded": False, "text": "x"})
                                for f, t in TYPES.items()))  # fmt: skip
    register = build.relink(saved, chunks)
    expired = next(i for i in register["items"] if i["due"] == "2026-05-20")
    assert expired["replaced_by"] is None and expired["claimed_by"]["file"] == "plant register.xlsx"
    assert register["summary"]["expired_not_replaced"] == 1
    assert json.loads(saved.read_text())["relinked_at"]


def test_extract_keeps_checked_items_and_lists_dropped_ones():
    items = [{k: v for k, v in i.items() if k != "file"} for i in (item(), item(date="2030-01-01"))]
    fake = FakeOpenAI(reply=json.dumps({"items": items}))
    chat = llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None)
    kept, dropped, _ = build.extract(chat, {"Training Matrix 2026 (current).xlsx": [chunk(MATRIX)]})
    assert [k["date"] for k in kept] == ["2026-11-12"] and kept[0]["document_number"] == "REG-001"
    assert [d["dropped"] for d in dropped] == ["date not in the quote"]
    call = fake.chat.completions.calls[0]
    assert call["response_format"]["json_schema"]["strict"] is True
    assert "=== page 1, sheet Matrix ===" in call["messages"][1]["content"]


def test_only_current_documents_of_the_dated_types_are_read(tmp_path):
    lines = [
        {"file": "a.xlsx", "doc_type": "register", "superseded": False, "text": "x"},
        {"file": "b.docx", "doc_type": "procedure", "superseded": False, "text": "x"},
        {"file": "c.pdf", "doc_type": "licence", "superseded": True, "text": "x"},
    ]
    path = tmp_path / "chunks.jsonl"
    path.write_text("\n".join(json.dumps(x) for x in lines))
    assert list(build.load_documents(path)) == ["a.xlsx"]


def test_the_eval_rechecks_every_date_against_the_pack():
    texts = {"m.xlsx": [MATRIX]}
    good = item(file="m.xlsx", due="2026-11-12", derived=False, sources=[{"file": "m.xlsx"}])
    assert expiry_register.date_in_document(good, texts) is None
    assert (
        expiry_register.date_in_document(good | {"quote": "W09 | Nobody | 12/11/2026"}, texts)
        == "quote not in the document"
    )
    assert expiry_register.date_in_document(good | {"due": "2027-01-01"}, texts).startswith("due date differs")
    assert expiry_register.matches(good, "m.xlsx", "Albrecht", "first aid")


def test_the_eval_fails_a_planted_expiry_that_the_register_marks_renewed():
    crane = item(kind="inspection", what="Annual inspection", holder="Vehicle loading crane", due="2026-05-20",
                 status="expired", replaced_by=None, file="crane truck annual inspection 2026.pdf")  # fmt: skip
    row = next(r for r in expiry_register.check_defects([crane]) if r["defect"] == "D12")
    assert row["ok"]
    row = next(
        r for r in expiry_register.check_defects([crane | {"replaced_by": "2027-05-20"}]) if r["defect"] == "D12"
    )
    assert not row["ok"] and row["statuses"] == ["expired, renewed"]
