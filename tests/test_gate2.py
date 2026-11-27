"""Gate 2 scoring (#25): which planted defects the gap report flags, and what's left over. No network."""

import json

import gate2
from fakes import FakeOpenAI

import llm
from ingestion import config

ITEMS = [
    {"id": "QH-001", "requirement": "Supply a public liability certificate.", "condition": "", "status": "Expired",
     "applies": "yes", "reason": "The certificate expired on 18/01/2027.", "citations": [{"file": "COC.pdf"}]},
    {"id": "QH-005", "requirement": "Disclose lost time injuries.", "condition": "", "status": "Missing",
     "applies": "yes", "reason": "No disclosure.", "citations": []},
    {"id": "QH-013", "requirement": "Have a risk process.", "condition": "If X", "status": "Met",
     "applies": "yes", "reason": "Procedure present.", "citations": [{"file": "Risk.docx"}]},
]  # fmt: skip
D01 = {
    "id": "D01",
    "kind": "defect",
    "area": "Insurance",
    "expected_status": "Expired",
    "file": "COC.pdf",
    "document_number": "PL-1",
    "title": "COC",
    "location": "Policy table",
    "note": "Expired 18/01/2027.",
}


def chat_replying(reply: dict):
    fake = FakeOpenAI(reply=json.dumps(reply))
    return llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None), fake


def test_the_judge_sees_the_problem_and_every_finding():
    chat, fake = chat_replying({"in_scope": True, "flagged": True, "findings": ["QH-001"], "reason": "Expired."})
    row, _ = gate2.judge_defect(chat, D01, ITEMS)
    assert (row["flagged"], row["findings"], row["statuses"]) == (True, ["QH-001"], ["Expired"])
    message = fake.chat.completions.calls[0]["messages"][1]["content"]
    assert "Planted problem D01 (kind: defect, expected status: Expired)" in message
    assert "- QH-013 | Met | applies: yes | Have a risk process. [condition: If X]" in message
    assert "cites: nothing" in message
    assert fake.chat.completions.calls[0]["response_format"]["json_schema"]["strict"] is True


def test_flagged_with_no_real_finding_is_not_flagged():
    chat, _ = chat_replying({"in_scope": True, "flagged": True, "findings": ["QH-999"], "reason": "?"})
    row, _ = gate2.judge_defect(chat, D01, ITEMS)
    assert not row["flagged"] and row["findings"] == []


def test_outcomes():
    def row(kind, in_scope, flagged):
        return {"kind": kind, "in_scope": in_scope, "flagged": flagged}

    assert gate2.outcome(row("defect", True, True)) == "caught"
    assert gate2.outcome(row("defect", True, False)) == "missed"
    assert gate2.outcome(row("defect", False, False)) == "out_of_scope"
    assert gate2.outcome(row("decoy", True, True)) == "false_positive"
    assert gate2.outcome(row("expiring", True, False)) == "correctly_left"


def test_summary_passes_only_with_no_misses_or_false_positives():
    rows = [
        {"id": "D01", "kind": "defect", "in_scope": True, "flagged": True, "findings": ["QH-001"], "outcome": "caught"},
        {"id": "D14", "kind": "defect", "in_scope": False, "flagged": False, "findings": [], "outcome": "out_of_scope"},
        {"id": "D18", "kind": "decoy", "in_scope": True, "flagged": False, "findings": [], "outcome": "correctly_left"},
    ]
    s = gate2.summarise(rows, ITEMS)
    assert s["passed"] and (s["caught"], s["out_of_scope"], s["in_scope_defects"]) == (1, 1, 1)
    assert s["unmatched_ids"] == ["QH-005"], "not Met and not a planted defect: for a person to review"
    rows[0] = rows[0] | {"flagged": False, "findings": [], "outcome": "missed"}
    assert not gate2.summarise(rows, ITEMS)["passed"]


def test_every_defect_row_has_what_the_judge_needs():
    for d in gate2.load_defects():
        assert d["kind"] in {"defect", "decoy", "extraction", "expiring"}
        assert d["file"] and d["note"], d["id"]
