"""Create the Azure AI Search index and load the chunks into it (#12).

    uv run python -m ingestion.index             # create or update the index, upload chunks, drop stale ones
    uv run python -m ingestion.index --recreate  # delete and rebuild: needed when a field's type changes

Reads data/cache/chunks.jsonl (from `ingestion.chunk`) and embeds each chunk
(`ingestion.embed`, cached), so the index holds both the text, for keyword
(BM25) search, and a vector, for vector search. Hybrid search uses both.
Change the embedding model or its dimensions and the index must be rebuilt
with --recreate.

Text fields use the Microsoft English analyser (stemming, so "isolate" finds
"isolation"). Metadata fields are filterable, so the API can narrow a search
to one document type, one file, current revisions only (`superseded eq false`),
or chunks with a date before the check date.

Scoring is plain BM25. A profile that boosted matches in the title, section
and document number scored worse on the test set (recall@5 0.66 against 0.74),
so there is none.
"""

from __future__ import annotations

import json
import sys

from ingestion.chunk import CHUNKS_PATH
from ingestion.config import ROOT, EmbeddingSettings, SearchSettings, SettingsError, credential

ANALYZER = "en.microsoft"
BATCH = 500
VECTOR_FIELD = "content_vector"
VECTOR_PROFILE = "hnsw"


def index_definition(name: str, dimensions: int | None = None):
    """The index schema. With `dimensions`, it also has the vector field and its HNSW settings."""
    from azure.search.documents.indexes.models import (
        HnswAlgorithmConfiguration,
        SearchableField,
        SearchField,
        SearchFieldDataType,
        SearchIndex,
        SimpleField,
        VectorSearch,
        VectorSearchProfile,
    )

    String, Int, Bool = SearchFieldDataType.String, SearchFieldDataType.Int32, SearchFieldDataType.Boolean
    strings = SearchFieldDataType.Collection(String)
    dates = SearchFieldDataType.Collection(SearchFieldDataType.DateTimeOffset)
    fields = [
        SimpleField(name="id", type=String, key=True),
        SearchableField(name="content", analyzer_name=ANALYZER),
        SearchableField(name="title", analyzer_name=ANALYZER, filterable=True),
        SearchableField(name="section", analyzer_name=ANALYZER),
        SearchableField(name="file", filterable=True, facetable=True),
        SearchField(name="copies", type=strings, filterable=True),
        SearchableField(name="document_number", filterable=True, facetable=True),
        SimpleField(name="doc_type", type=String, filterable=True, facetable=True),
        SimpleField(name="revision", type=String, filterable=True),
        SimpleField(name="superseded", type=Bool, filterable=True, facetable=True),
        SimpleField(name="page", type=Int, filterable=True, sortable=True),
        SimpleField(name="sheet", type=String, filterable=True),
        SearchField(name="dates", type=dates, filterable=True),
        SimpleField(name="ocr", type=Bool, filterable=True, facetable=True),
        SimpleField(name="parser", type=String, filterable=True),
        SimpleField(name="sha256", type=String, filterable=True),
        SimpleField(name="chunk", type=Int, filterable=True, sortable=True),
    ]
    if not dimensions:
        return SearchIndex(name=name, fields=fields)
    # HNSW: the standard approximate nearest-neighbour index, cosine similarity by default.
    # Not returned in results (hidden): nobody needs 1,536 numbers back.
    fields.append(
        SearchField(
            name=VECTOR_FIELD,
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            hidden=True,
            vector_search_dimensions=dimensions,
            vector_search_profile_name=VECTOR_PROFILE,
        )
    )
    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw-config")],
        profiles=[VectorSearchProfile(name=VECTOR_PROFILE, algorithm_configuration_name="hnsw-config")],
    )
    return SearchIndex(name=name, fields=fields, vector_search=vector_search)


def to_document(chunk: dict) -> dict:
    """A chunk as an index document: `text` becomes `content`, dates become DateTimeOffset values."""
    keep = (
        "id",
        "title",
        "section",
        "file",
        "copies",
        "document_number",
        "doc_type",
        "revision",
        "superseded",
        "page",
        "sheet",
    )
    doc = {k: chunk[k] for k in keep}
    return doc | {
        "content": chunk["text"],
        "dates": [f"{d}T00:00:00Z" for d in chunk["dates"]],
        "ocr": chunk["ocr"],
        "parser": chunk["parser"],
        "sha256": chunk["sha256"],
        "chunk": chunk["chunk"],
    }


def load_chunks() -> list[dict]:
    if not CHUNKS_PATH.exists():
        raise SystemExit(f"No {CHUNKS_PATH.relative_to(ROOT)}. Run: uv run python -m ingestion.chunk")
    return [json.loads(line) for line in CHUNKS_PATH.open()]


def main(argv: list[str]) -> int:
    from azure.core.exceptions import ResourceNotFoundError
    from azure.search.documents import SearchClient
    from azure.search.documents.indexes import SearchIndexClient

    from ingestion.embed import embed_chunks

    try:
        settings = SearchSettings.load()
        embedding = EmbeddingSettings.load()
    except SettingsError as e:
        print(e)
        return 1
    chunks = load_chunks()
    vectors, embedded = embed_chunks(chunks, embedding)
    cred = credential()
    indexes = SearchIndexClient(settings.endpoint, cred)
    if "--recreate" in argv:
        try:
            indexes.delete_index(settings.index)
            print(f"Deleted index {settings.index}")
        except ResourceNotFoundError:
            pass
    indexes.create_or_update_index(index_definition(settings.index, embedding.dimensions))

    client = SearchClient(settings.endpoint, settings.index, cred)
    docs = [to_document(c) | {VECTOR_FIELD: vectors[c["id"]]} for c in chunks]
    failed = []
    for i in range(0, len(docs), BATCH):
        failed += [r for r in client.merge_or_upload_documents(docs[i : i + BATCH]) if not r.succeeded]
    for r in failed:
        print(f"  failed {r.key}: {r.error_message}")

    # Chunks that are no longer produced (a document changed or left the pack) are removed.
    wanted = {d["id"] for d in docs}
    present = {r["id"] for r in client.search(search_text="*", select=["id"], top=100_000)}
    stale = sorted(present - wanted)
    if stale:
        client.delete_documents([{"id": k} for k in stale])
    print(
        f"Index {settings.index}: {len(docs) - len(failed)} chunks uploaded, {len(failed)} failed, "
        f"{len(stale)} stale removed. {embedded} chunks embedded now ({embedding.deployment}), "
        f"{len(docs) - embedded} from the cache."
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
