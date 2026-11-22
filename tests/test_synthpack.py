"""Tests for the synthetic pack generator and its checks (#6, #7)."""

import datetime as dt

import build
import check
import pytest


def test_parse_md_blocks():
    blocks = build.parse_md(
        "# Title\n\nSome **bold** text\nwrapped.\n\n- one\n- two\n\n1. first\n2. second\n\n"
        "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n> note\n\n\\pagebreak\n"
    )
    assert blocks == [
        ("h", 1, "Title"),
        ("p", "Some **bold** text wrapped."),
        ("ul", ["one", "two"]),
        ("ol", ["first", "second"]),
        ("table", [["A", "B"], ["1", "2"]]),
        ("note", "note"),
        ("pagebreak",),
    ]


def test_fill_formats_dates_and_rejects_unknown_placeholders():
    doc = {"id": "x", "issued": dt.date(2026, 3, 2)}
    assert build.fill("{{issued}} / {{issued_long}}", doc, {}) == "02/03/2026 / 2 March 2026"
    with pytest.raises(KeyError):
        build.fill("{{nope}}", doc, {})


def test_apply_text_requires_exact_match_count():
    patch = [("D99", {"find": "cat", "replace": "dog"})]
    assert build.apply_text("a cat", patch, "doc") == "a dog"
    with pytest.raises(ValueError, match="0 matches"):
        build.apply_text("a bird", patch, "doc")
    with pytest.raises(ValueError, match="2 matches"):
        build.apply_text("cat cat", patch, "doc")


def test_apply_text_all_and_truncate():
    patches = [
        ("D98", {"find": "a", "replace": "b", "all": True}),
        ("D99", {"truncate_from": "## End"}),
    ]
    assert build.apply_text("aa\n\n## End\nmore", patches, "doc") == "bb\n"


def test_remove_patch_drops_document():
    doc = {"id": "x", "issued": dt.date(2026, 1, 1)}
    assert build.apply_register(doc, [("D01", {"remove": True})]) is None
    patched = build.apply_register(doc, [("D01", {"register": {"issued": dt.date(2025, 1, 1)}})])
    assert patched["issued"] == dt.date(2025, 1, 1)
    assert doc["issued"] == dt.date(2026, 1, 1), "register overrides must not change the original"


def test_pack_sources_and_defects_are_consistent(capsys):
    assert check.main() == 0, capsys.readouterr().out
