"""Tests for the search index (#12), retrieval scoring and superseded revisions. No network."""

import pytest
import retrieval

from ingestion import chunk, config, index


def test_index_schema_key_and_filters():
    definition = index.index_definition("test-index")
    fields = {f.name: f for f in definition.fields}
    assert fields["id"].key
    for name in ("content", "title", "section", "file", "document_number"):
        assert fields[name].searchable, f"{name} should be searchable"
    for name in ("file", "document_number", "doc_type", "revision", "superseded", "page", "dates", "ocr"):
        assert fields[name].filterable, f"{name} should be filterable"
    assert fields["content"].analyzer_name == "en.microsoft"
    assert not definition.scoring_profiles, "plain BM25 scored better than the heading boost"


def test_every_chunk_field_reaches_the_index():
    c = {
        "id": "abc-000",
        "file": "a.pdf",
        "document_number": "IVH-HSE-PRO-001",
        "title": "T",
        "doc_type": "procedure",
        "revision": "B",
        "copies": [],
        "superseded": False,
        "page": 2,
        "sheet": None,
        "section": "S",
        "dates": ["2027-02-01"],
        "ocr": True,
        "parser": "document-intelligence",
        "sha256": "f" * 64,
        "chunk": 0,
        "text": "Hello",
    }
    doc = index.to_document(c)
    assert doc["content"] == "Hello" and "text" not in doc
    assert doc["dates"] == ["2027-02-01T00:00:00Z"]
    schema = {f.name for f in index.index_definition("x").fields}
    assert set(doc) == schema, "the document and the schema must have the same fields"


def test_revision_order():
    assert chunk.revision_key("B") > chunk.revision_key("A")
    assert chunk.revision_key("AA") > chunk.revision_key("Z")
    assert chunk.revision_key("10") > chunk.revision_key("9")


def test_older_revision_is_superseded():
    chunks = [
        {"document_number": "IVH-HSE-PLN-001", "revision": "A"},
        {"document_number": "IVH-HSE-PLN-001", "revision": "B"},
        {"document_number": "IVH-HSE-PRO-002", "revision": "C"},
        {"document_number": "SAMPLE-WC-1", "revision": None},
        {"document_number": None, "revision": None},
    ]
    chunk.mark_superseded(chunks)
    assert [c["superseded"] for c in chunks] == [True, False, False, False, False]


def test_retrieval_counts_copies_and_photos_as_the_right_file():
    question = {"sources": [{"file": "First aid certs - all.pdf", "evidence": ["Kaylee Barnes", "Liam Fraser"]}]}
    twins = {"First aid certs - all.pdf": {"IMG_1.jpg"}, "IMG_1.jpg": {"First aid certs - all.pdf"}}
    photo = {"file": "IMG_1.jpg", "copies": [], "content": "Statement of attainment: Kaylee  Barnes"}
    other = {"file": "Training Matrix.xlsx", "copies": [], "content": "Liam Fraser"}
    assert retrieval.score(question, [photo, other], twins) == (1, 2), "the matrix is not the cited file"
    copy = {"file": "x (1).pdf", "copies": ["First aid certs - all.pdf"], "content": "Liam Fraser"}
    assert retrieval.score(question, [photo, copy], twins) == (2, 2)


def test_photo_twins_link_both_ways():
    twins = retrieval.photo_twins()
    assert "IMG_20251114_162212.jpg" in twins["First aid certs - all.pdf"]
    assert twins["IMG_20251114_162212.jpg"] == {"First aid certs - all.pdf"}


def test_search_settings_required(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)  # no .env there
    monkeypatch.delenv("AZURE_SEARCH_ENDPOINT", raising=False)
    monkeypatch.setenv("AZURE_SEARCH_INDEX", "packcheck-chunks")
    with pytest.raises(config.SettingsError, match="AZURE_SEARCH_ENDPOINT"):
        config.SearchSettings.load()
