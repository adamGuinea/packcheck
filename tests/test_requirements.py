"""Requirement extraction (#16): windows, quote checks, page ownership, numbering. No network."""

import json

from fakes import FakeOpenAI

import llm
from ingestion import config
from requirements import extract

PAGES = [
    (1, "Supply Workcover workers compensation insurance certificates of currency."),
    (2, "Does your company have a written health and safety\npolicy? E.g. Copy of a Health and Safety Policy"),
    (3, "Does your company have a permit to work system (e.g. for hot works or excavations)? Does your"),
    (4, "company have a process for recording incidents?"),
]
SOURCE = {"title": "Prequalification", "publisher": "A principal"}


def item(text, quote, page, category="Other"):
    return {
        "text": text,
        "section": "",
        "category": category,
        "condition": "",
        "evidence": [],
        "quote": quote,
        "page": page,
    }


def test_windows_have_a_page_either_side():
    ws = extract.windows(PAGES, size=2)
    assert [([n for n, _ in w.targets], w.before and w.before[0], w.after and w.after[0]) for w in ws] == [
        ([1, 2], None, 3),
        ([3, 4], 2, None),
    ]
    message = extract.user_message(SOURCE, ws[1])
    assert "=== CONTEXT page 2 (before) ===" in message and "=== TARGET page 4 ===" in message


def test_locate_ignores_case_whitespace_and_runs_across_a_page_break():
    assert extract.locate("written health and safety policy", PAGES) == 2
    assert extract.locate("WORKCOVER   workers compensation", PAGES) == 1
    assert extract.locate("Does your company have a process for recording incidents", PAGES) == 3
    assert extract.locate("a quote that isn't there", PAGES) is None


def test_check_takes_the_page_from_the_quote_and_drops_the_previous_windows_items():
    w = extract.windows(PAGES, size=2)[1]
    kept, dropped = extract.check(
        [
            item("Have a written health and safety policy.", "written health and safety policy", 3),
            item("Have a permit to work system.", "permit to work system", 4),  # wrong page from the model
            item("Have an incident process.", "not in the document", 4),
        ],
        w,
    )
    assert dropped == 1, "its quote is on the page before the targets: the previous window took it"
    assert [(k["text"], k["page"], k["quote_verified"]) for k in kept] == [
        ("Have a permit to work system.", 3, True),
        ("Have an incident process.", 4, False),
    ]


def test_numbering_is_in_page_order_and_repeats_are_dropped():
    items = [
        item("B", "b", 2) | {"quote_verified": True},
        item("A", "a", 1) | {"quote_verified": True},
        item("b ", "b", 2) | {"quote_verified": True},
    ]
    numbered = extract.number(extract.unique(items), "QH")
    assert [(r["id"], r["text"]) for r in numbered] == [("QH-001", "A"), ("QH-002", "B")]


def test_extract_end_to_end_with_a_fake_model():
    reply = {"requirements": [item("Have a written health and safety policy.", "written health and safety policy", 2)]}
    fake = FakeOpenAI(reply=json.dumps(reply))
    chat = llm.AzureChat(config.ChatSettings("azure-openai", "https://x", "grok-4.7"), client=fake, log_path=None)
    requirements, dropped, usage = extract.extract(chat, SOURCE, PAGES[:2], "QH")
    assert [(r["id"], r["page"], r["quote_verified"]) for r in requirements] == [("QH-001", 2, True)]
    assert dropped == 0 and len(usage) == 1
    call = fake.chat.completions.calls[0]
    assert call["response_format"]["json_schema"]["strict"] is True
    schema = call["response_format"]["json_schema"]["schema"]["properties"]["requirements"]["items"]
    assert set(schema["required"]) == {"text", "section", "category", "condition", "evidence", "quote", "page"}
    assert extract.summary(requirements)["by_category"] == {"Other": 1}


def test_categories_include_every_defect_area():
    import csv

    areas = {r["area"] for r in csv.DictReader((config.ROOT / "eval" / "defects.csv").open())}
    assert areas <= set(extract.CATEGORIES), "the gap checker lines requirements up with defects by area"


def test_principals_are_in_the_sources_list():
    for source_id in extract.PRINCIPALS:
        assert extract.load_source(source_id)["role"] == "principal"
