"""Tests for the public source list (#4). They never download anything."""

import fetch_public
import pytest

SOURCES = fetch_public.load_sources()
LOCK = fetch_public.load_lock()


def test_ids_and_files_are_unique():
    assert len({s["id"] for s in SOURCES}) == len(SOURCES)
    assert len({s["file"] for s in SOURCES}) == len(SOURCES)


@pytest.mark.parametrize("source", SOURCES, ids=lambda s: s["id"])
def test_source_is_complete(source):
    for field in ("file", "title", "publisher", "url", "licence", "role", "use"):
        assert source.get(field), f"missing {field}"
    assert source["url"].startswith("https://")
    assert source["licence"] in fetch_public.LICENCES
    assert source["role"] in {"law", "regulator", "guidance", "principal"}
    assert source["file"].endswith((".pdf", ".html"))
    if source["licence"] == "cc-by-4.0":
        assert source.get("licence_url"), "CC BY material needs the publisher's licence statement for attribution"


def test_two_principals_are_covered():
    """#16 and #17 need requirement documents from two principals."""
    publishers = {s["publisher"] for s in SOURCES if s["role"] == "principal"}
    assert len(publishers) >= 2


def test_lock_matches_sources():
    assert set(LOCK) <= {s["id"] for s in SOURCES}, "lock has entries for sources that no longer exist"
    for sid, rec in LOCK.items():
        assert len(rec["sha256"]) == 64
        assert rec["file"] == next(s["file"] for s in SOURCES if s["id"] == sid)


def test_sources_md_is_up_to_date(tmp_path, monkeypatch):
    out = tmp_path / "SOURCES.md"
    monkeypatch.setattr(fetch_public, "SOURCES_MD", out)
    fetch_public.write_sources_md(SOURCES, LOCK)
    committed = (fetch_public.PUBLIC / "SOURCES.md").read_text()
    assert out.read_text() == committed, "SOURCES.md is stale: run tools/fetch_public.py --sources-md"


def test_downloads_are_not_committed():
    ignore = (fetch_public.ROOT / ".gitignore").read_text()
    assert "data/public/*" in ignore
    for name in ("!data/public/sources.yaml", "!data/public/sources.lock.json", "!data/public/SOURCES.md"):
        assert name in ignore
