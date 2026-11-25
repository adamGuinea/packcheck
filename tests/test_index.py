"""Search index, embeddings and search modes (#12), retrieval scoring, superseded revisions. No network."""

import pytest
import retrieval

from ingestion import chunk, config, embed, index, search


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


def test_vector_field_only_with_dimensions():
    assert "content_vector" not in {f.name for f in index.index_definition("x").fields}
    definition = index.index_definition("x", dimensions=1536)
    vector = {f.name: f for f in definition.fields}["content_vector"]
    assert vector.vector_search_dimensions == 1536
    assert vector.hidden, "vectors are not returned in results"
    assert vector.vector_search_profile_name in {p.name for p in definition.vector_search.profiles}


# --- Embeddings and search modes, with fake clients ---------------------------


class FakeEmbeddings:
    def __init__(self):
        self.calls = []

    def create(self, model, input, dimensions, extra_body):
        from types import SimpleNamespace

        self.calls.append({"model": model, "input": list(input), "dimensions": dimensions, "extra_body": extra_body})
        data = [SimpleNamespace(index=i, embedding=[float(len(t)), 0.0]) for i, t in enumerate(input)]
        return SimpleNamespace(data=list(reversed(data)))  # out of order on purpose


class FakeOpenAI:
    def __init__(self):
        self.embeddings = FakeEmbeddings()


def chunk_for(cid: str, text: str) -> dict:
    return {"id": cid, "title": "T", "document_number": None, "revision": None, "section": None, "text": text}


def test_embed_keeps_order_and_sends_input_type_only_when_set():
    fake = FakeOpenAI()
    plain = config.EmbeddingSettings("https://x", "embed", 2, input_type=False)
    assert embed.embed(fake, plain, ["a", "bbb"], "query") == [[1.0, 0.0], [3.0, 0.0]]
    assert fake.embeddings.calls[-1]["extra_body"] is None
    typed = config.EmbeddingSettings("https://x", "embed", 2, input_type=True)
    embed.embed(fake, typed, ["a"], "query")
    assert fake.embeddings.calls[-1]["extra_body"] == {"input_type": "query"}


def test_embed_chunks_uses_the_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(embed, "CACHE", tmp_path)
    settings = config.EmbeddingSettings("https://x", "embed", 2, input_type=False)
    fake = FakeOpenAI()
    chunks = [chunk_for("a-000", "one"), chunk_for("b-000", "two"), chunk_for("c-000", "one")]
    vectors, new = embed.embed_chunks(chunks, settings, fake)
    assert new == 2, "identical texts are embedded once"
    assert set(vectors) == {"a-000", "b-000", "c-000"} and vectors["a-000"] == vectors["c-000"]
    vectors, new = embed.embed_chunks([*chunks, chunk_for("d-000", "three")], settings, fake)
    assert new == 1 and len(fake.embeddings.calls) == 2, "only the new chunk is embedded"


class FakeSearch:
    def __init__(self):
        self.kwargs = None

    def search(self, **kwargs):
        self.kwargs = kwargs
        return []


def test_search_modes():
    fake = FakeSearch()
    search.search(fake, "q", mode="keyword")
    assert fake.kwargs["search_text"] == "q" and fake.kwargs["vector_queries"] is None
    search.search(fake, "q", mode="vector", vector=[0.1, 0.2])
    assert fake.kwargs["search_text"] is None and fake.kwargs["vector_queries"][0].k_nearest_neighbors == 5
    search.search(fake, "q", mode="hybrid", vector=[0.1, 0.2], filter=search.CURRENT)
    vq = fake.kwargs["vector_queries"][0]
    assert fake.kwargs["search_text"] == "q" and vq.k_nearest_neighbors == search.HYBRID_K
    assert vq.fields == "content_vector" and fake.kwargs["filter"] == search.CURRENT
    with pytest.raises(ValueError):
        search.search(fake, "q", mode="semantic")


def test_embedding_settings_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://x.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "embed-v-4-0")
    monkeypatch.delenv("AZURE_OPENAI_EMBEDDING_DIMENSIONS", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_EMBEDDING_INPUT_TYPE", raising=False)
    s = config.EmbeddingSettings.load()
    assert (s.deployment, s.dimensions, s.input_type) == ("embed-v-4-0", 1536, False)
