"""Embeddings for chunks and questions (#12).

    uv run python -m ingestion.embed     # embed every chunk not cached yet; prints what it did

`ingestion.index` calls this itself, so running it on its own is only for a look.

An embedding is a list of numbers that stands for a text's meaning, so texts
that mean similar things are close together even with no words in common
(docs/how-it-works.md). Chunks are embedded once, at indexing time, from
`chunk.embedding_text()`: a lead line naming the document and section, then the
text. Questions are embedded when they're asked.

The model is whatever AZURE_OPENAI_EMBEDDING_DEPLOYMENT names (Cohere embed v4
today), called through Azure's OpenAI-compatible v1 endpoint with Entra ID.
Cohere models embed a question and a passage differently (`input_type`), which
AZURE_OPENAI_EMBEDDING_INPUT_TYPE=true switches on.

Chunk vectors are cached in data/cache/embeddings/, keyed by the deployment,
dimensions and a hash of the exact text, so re-indexing only embeds chunks
that changed.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from ingestion.config import ROOT, EmbeddingSettings, SettingsError, credential

CACHE = ROOT / "data" / "cache" / "embeddings"
BATCH = 96  # Cohere's limit per request
SCOPE = "https://cognitiveservices.azure.com/.default"


def client(settings: EmbeddingSettings):
    from azure.identity import get_bearer_token_provider
    from openai import OpenAI

    base = settings.endpoint.rstrip("/") + "/openai/v1/"
    return OpenAI(base_url=base, api_key=get_bearer_token_provider(credential(), SCOPE))


def embed(openai_client, settings: EmbeddingSettings, texts: list[str], kind: str) -> list[list[float]]:
    """Vectors for `texts`, in order. `kind` is "document" for chunks, "query" for questions."""
    extra = {"input_type": kind} if settings.input_type else None
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        r = openai_client.embeddings.create(
            model=settings.deployment, input=texts[i : i + BATCH], dimensions=settings.dimensions, extra_body=extra
        )
        out += [d.embedding for d in sorted(r.data, key=lambda d: d.index)]
    return out


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def cache_path(settings: EmbeddingSettings) -> Path:
    kind = "typed" if settings.input_type else "plain"
    return CACHE / f"{settings.deployment}-{settings.dimensions}-{kind}.jsonl"


def load_cache(path: Path) -> dict[str, list[float]]:
    if not path.exists():
        return {}
    return {row["key"]: row["vector"] for row in map(json.loads, path.open())}


def embed_chunks(chunks: list[dict], settings: EmbeddingSettings | None = None, openai_client=None):
    """Chunk id -> vector for every chunk, embedding only texts not in the cache. Returns (vectors, newly embedded)."""
    from ingestion.chunk import embedding_text

    settings = settings or EmbeddingSettings.load()
    path = cache_path(settings)
    cached = load_cache(path)
    texts = {c["id"]: embedding_text(c) for c in chunks}
    todo = sorted({text_key(t): t for t in texts.values() if text_key(t) not in cached}.items())
    if todo:
        vectors = embed(openai_client or client(settings), settings, [t for _, t in todo], "document")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            for (key, _), vector in zip(todo, vectors, strict=True):
                cached[key] = vector
                f.write(json.dumps({"key": key, "vector": vector}) + "\n")
    return {cid: cached[text_key(t)] for cid, t in texts.items()}, len(todo)


def main() -> int:
    from ingestion.index import load_chunks

    try:
        settings = EmbeddingSettings.load()
    except SettingsError as e:
        print(e)
        return 1
    chunks = load_chunks()
    vectors, new = embed_chunks(chunks, settings)
    print(
        f"{len(vectors)} chunks, {new} embedded now, {len(vectors) - new} from the cache "
        f"({settings.deployment}, {settings.dimensions} dimensions). Cache: {cache_path(settings).relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
