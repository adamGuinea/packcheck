"""The hand-made requirement lists and the extraction scorer (#17). No network."""

import json

import extraction
import pytest
from fakes import FakeOpenAI

import llm
from ingestion import config
from requirements.extract import CATEGORIES

HAND = [
    {"id": "H-1", "page": 1, "requirement": "Provide a public liability certificate."},
    {"id": "H-2", "page": 1, "requirement": "Provide a WorkCover certificate."},
    {"id": "H-3", "page": 3, "requirement": "Have a written health and safety policy."},
]
EXTRACTED = [
    {"id": "QH-001", "page": 1, "text": "Supply public liability certificates of currency.", "evidence": ["COC"]},
    {"id": "QH-002", "page": 3, "text": "Have a written health and safety policy."},
    {"id": "QH-003", "page": 4, "text": "Complete Section 1 only."},
]


@pytest.mark.parametrize("document", extraction.DOCUMENTS)
def test_hand_made_lists_are_well_formed(document):
    hand = extraction.load_hand(document)
    ids = [h["id"] for h in hand]
    assert len(ids) == len(set(ids)), "ids are unique"
    for h in hand:
        assert set(h) >= {"id", "page", "where", "requirement", "category", "condition"}, h["id"]
        assert h["category"] in CATEGORIES, h["id"]
        assert isinstance(h["page"], int) and h["page"] >= 1, h["id"]
        assert len(h["requirement"]) <= 250, f"{h['id']}: keep it short, in our own words (REQ-4)"


def test_groups_are_one_per_page_in_order():
    groups = extraction.by_page([HAND[2], HAND[0], HAND[1]])
    assert [[h["id"] for h in g] for g in groups] == [["H-1", "H-2"], ["H-3"]]


def test_judge_verdicts_drop_unknown_ids_and_fill_gaps():
    reply = {
        "results": [
            {"id": "H-1", "verdict": "found", "matched": ["QH-001", "QH-999"], "reason": "same certificate"},
            {"id": "H-2", "verdict": "found", "matched": ["QH-999"], "reason": "made-up id"},
        ]
    }
    fake = FakeOpenAI(reply=json.dumps(reply))
    chat = llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None)
    verdicts, _ = extraction.judge_group(chat, HAND[:2], EXTRACTED)
    assert verdicts[0] == {"id": "H-1", "verdict": "found", "matched": ["QH-001"], "reason": "same certificate"}
    assert verdicts[1]["verdict"] == "missing", "found with no real item behind it counts as missing"
    call = fake.chat.completions.calls[0]
    assert call["response_format"]["json_schema"]["strict"] is True
    assert "- H-1 (page 1): Provide a public liability certificate." in call["messages"][1]["content"]
    assert (
        "- QH-001 (page 1): Supply public liability certificates of currency. Evidence: COC."
        in (call["messages"][1]["content"])
    )
    assert "- QH-003 (page 4): Complete Section 1 only." in call["messages"][1]["content"]


def test_judge_with_no_verdict_for_an_item_counts_it_missing():
    fake = FakeOpenAI(reply=json.dumps({"results": []}))
    chat = llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None)
    verdicts, _ = extraction.judge_group(chat, HAND[2:], EXTRACTED)
    assert verdicts == [{"id": "H-3", "verdict": "missing", "matched": [], "reason": "no verdict from the judge"}]


def test_summary_recall_and_unmatched():
    verdicts = [
        {"id": "H-1", "verdict": "found", "matched": ["QH-001"], "reason": ""},
        {"id": "H-2", "verdict": "missing", "matched": [], "reason": ""},
        {"id": "H-3", "verdict": "partial", "matched": ["QH-002"], "reason": ""},
    ]
    s = extraction.summarise(HAND, verdicts, EXTRACTED)
    assert (s["found"], s["partial"], s["missing"]) == (1, 1, 1)
    assert (s["recall"], s["recall_with_partial"]) == (0.333, 0.667)
    assert s["unmatched_ids"] == ["QH-003"] and s["unmatched_extracted"] == 1
