"""The answer evaluation runner (#36): citation matching, scoring and summaries. No network."""

import json

import pytest
import run_qa
from fakes import FakeOpenAI

import llm
from ingestion import config

PDF = {"file": "COC Public Liability 26-27.pdf", "page": 1}
XLSX = {"file": "Training Matrix 2026 (current).xlsx", "page": None}
ANSWERABLE = {"id": "Q048", "answerable": True, "sources": [PDF], "question": "q", "answer": "a"}
UNANSWERABLE = {"id": "Q074", "answerable": False, "sources": [], "question": "q", "answer": run_qa.NOT_FOUND}


def response(found=True, answer="No, it expired.", citations=(), retrieved=()):
    return {"found": found, "answer": answer, "citations": list(citations), "retrieved": list(retrieved)}


def cite(file, page=None, verified=True):
    return {"file": file, "page": page, "quoteVerified": verified}


def test_aliases_cover_copies_and_photos():
    alias = run_qa.aliases()
    assert alias["WorkCover COC (1).pdf"] == ("WorkCover COC.pdf", None)
    assert alias["IMG_20260120_091547.jpg"] == ("COC Public Liability 26-27.pdf", 1)


def test_citation_matching():
    alias = {"IMG_1.jpg": (PDF["file"], 1), "copy.pdf": (PDF["file"], None)}
    assert run_qa.cites_source(cite(PDF["file"], 1), PDF, alias)
    assert not run_qa.cites_source(cite(PDF["file"], 2), PDF, alias), "wrong page"
    assert run_qa.cites_source(cite("IMG_1.jpg", 1), PDF, alias), "a photo of the page"
    assert run_qa.cites_source(cite("copy.pdf", 1), PDF, alias), "a byte-identical copy"
    assert run_qa.cites_source(cite(XLSX["file"]), XLSX, alias), "Excel is cited by sheet, so any page"
    assert not run_qa.cites_source(cite("other.pdf", 1), PDF, alias)


def test_unanswerable_must_be_declined_with_the_exact_phrase():
    declined = run_qa.score(UNANSWERABLE, response(found=False, answer=run_qa.NOT_FOUND), None, {})
    assert declined["passed"] and declined["outcome"] == "declined"
    answered = run_qa.score(UNANSWERABLE, response(found=True, answer="Yes"), None, {})
    assert not answered["passed"] and answered["outcome"] == "answered_unanswerable"


def test_answerable_needs_a_correct_answer_and_a_right_citation():
    right = [cite(PDF["file"], 1)]
    ok = run_qa.score(ANSWERABLE, response(citations=right, retrieved=[PDF]), {"verdict": "correct"}, {})
    assert ok["passed"] and ok["right_citation"] and ok["source_retrieved"]
    partial = run_qa.score(ANSWERABLE, response(citations=right), {"verdict": "partial"}, {})
    assert not partial["passed"] and partial["outcome"] == "partial"
    wrong_page = run_qa.score(ANSWERABLE, response(citations=[cite(PDF["file"], 2)]), {"verdict": "correct"}, {})
    assert not wrong_page["passed"] and not wrong_page["right_citation"]
    declined = run_qa.score(ANSWERABLE, response(found=False, answer=run_qa.NOT_FOUND), None, {})
    assert declined["outcome"] == "wrongly_declined" and not declined["passed"]
    flagged = run_qa.score(ANSWERABLE, response(citations=[cite(PDF["file"], 1, verified=False)]), None, {})
    assert flagged["unverified_quotes"] == 1 and flagged["outcome"] == "incorrect", "no verdict counts as incorrect"


def test_judge_asks_for_a_strict_grade():
    fake = FakeOpenAI(reply=json.dumps({"verdict": "partial", "missing": ["no renewal"], "wrong": [], "reason": "r"}))
    chat = llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None)
    verdict = run_qa.judge(chat, {"question": "Is it current?", "answer": "No. No renewal."}, "No.")
    assert verdict["verdict"] == "partial" and verdict["missing"] == ["no renewal"]
    call = fake.chat.completions.calls[0]
    assert call["response_format"]["json_schema"]["strict"] is True
    assert "Expected answer: No. No renewal." in call["messages"][1]["content"]


def test_summary_counts():
    usage = {"inputTokens": 100, "outputTokens": 20, "reasoningTokens": 10, "searchMs": 500, "modelMs": 4500}
    usage["model"] = "m"

    def row(answerable, outcome, passed, unverified=0):
        score = {"outcome": outcome, "passed": passed, "unverified_quotes": unverified}
        if answerable:
            score["right_citation"] = True
        return {"answerable": answerable, "score": score}

    rows = [row(True, "correct", True), row(True, "partial", False, 1), row(False, "declined", True)]
    for r in rows:
        r["response"] = {"usage": usage}
    s = run_qa.summarise(rows)
    assert (s["questions"], s["passed"], s["unverified_quotes"]) == (3, 2, 1)
    assert s["answerable"] == {
        "n": 2,
        "correct": 1,
        "partial": 1,
        "incorrect": 0,
        "wrongly_declined": 0,
        "right_citation": 2,
        "passed": 1,
    }
    assert s["unanswerable"] == {"n": 1, "declined": 1, "answered": 0}
    assert s["tokens"]["ask_input"] == 300 and s["latency_ms"] == {"median": 5000, "max": 5000}


def test_select_subsets():
    qs = [
        {"id": "Q1", "category": "date", "gate1": True},
        {"id": "Q2", "category": "lookup", "gate1": False},
    ]
    assert run_qa.select(qs, [])[0] == [qs[0]], "Gate 1 by default"
    assert run_qa.select(qs, ["--all"]) == (qs, "all")
    assert run_qa.select(qs, ["--ids", "Q2"]) == ([qs[1]], "ids")
    assert run_qa.select(qs, ["--category", "lookup"]) == ([qs[1]], "lookup")
    with pytest.raises(SystemExit):
        run_qa.select(qs, ["--ids", "Q9"])


def test_results_never_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(run_qa, "RESULTS", tmp_path)
    first = run_qa.results_path("2026-11-26", "abc1234", "gate1")
    first.write_text("{}")
    assert run_qa.results_path("2026-11-26", "abc1234", "gate1").name == "2026-11-26-abc1234-gate1-2.json"
