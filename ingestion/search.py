"""Search the index and eyeball the top results for a question (#12).

    uv run python -m ingestion.search "Who holds a dogging licence?"
    uv run python -m ingestion.search --filter "doc_type eq 'swms'" "What PPE is needed for flushing?"
    uv run python -m ingestion.search --current "..."     # current revisions only
    uv run python -m ingestion.search --mode keyword "..." # keyword | vector | hybrid (default)

Three ways to search (docs/how-it-works.md):

- keyword: BM25 over the text. Good at exact terms: numbers, names, codes.
- vector:  the question's embedding against each chunk's. Good at meaning:
           "forklift" finds "LF".
- hybrid:  both, merged by Azure with reciprocal rank fusion. Each side
           contributes its top HYBRID_K, and the best fused results are returned.
"""

from __future__ import annotations

import sys

from ingestion.config import EmbeddingSettings, SearchSettings, SettingsError, credential
from ingestion.index import VECTOR_FIELD

SELECT = [
    "id",
    "file",
    "copies",
    "page",
    "sheet",
    "section",
    "document_number",
    "revision",
    "superseded",
    "doc_type",
    "content",
]
CURRENT = "superseded eq false"
MODES = ("keyword", "vector", "hybrid")
DEFAULT_MODE = "hybrid"
HYBRID_K = 50  # candidates each side contributes to the fusion


def client():
    from azure.search.documents import SearchClient

    settings = SearchSettings.load()
    return SearchClient(settings.endpoint, settings.index, credential())


def question_vectors(questions: list[str]) -> list[list[float]]:
    """Embed questions (as queries, not documents) with the same model the chunks were embedded with."""
    from ingestion.embed import client as embed_client
    from ingestion.embed import embed

    settings = EmbeddingSettings.load()
    return embed(embed_client(settings), settings, questions, "query")


def search(
    search_client,
    question: str,
    top: int = 5,
    filter: str | None = None,
    mode: str = DEFAULT_MODE,
    vector: list[float] | None = None,
):
    """The top chunks for a question, best first, each with its search score as `score`.

    `vector` is the question's embedding (from question_vectors), needed for vector and hybrid modes.
    Scores are not comparable across modes: BM25 for keyword, similarity for vector, fused rank for hybrid.
    """
    from azure.search.documents.models import VectorizedQuery

    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    if mode != "keyword" and vector is None:
        vector = question_vectors([question])[0]
    vector_queries = None
    if mode != "keyword":
        k = top if mode == "vector" else max(top, HYBRID_K)
        vector_queries = [VectorizedQuery(vector=vector, k_nearest_neighbors=k, fields=VECTOR_FIELD)]
    results = search_client.search(
        search_text=None if mode == "vector" else question,
        vector_queries=vector_queries,
        top=top,
        filter=filter,
        search_mode="any",
        query_type="simple",
        select=SELECT,
    )
    return [{k: r.get(k) for k in SELECT} | {"score": r["@search.score"]} for r in results]


def option(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


def main(argv: list[str]) -> int:
    filters = [f for f in (option(argv, "--filter"), CURRENT if "--current" in argv else None) if f]
    filter = " and ".join(f"({f})" for f in filters) or None
    mode = option(argv, "--mode") or DEFAULT_MODE
    words = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] not in OPTS)]
    if not words:
        print(__doc__)
        return 1
    try:
        found = search(client(), " ".join(words), filter=filter, mode=mode)
    except (SettingsError, ValueError) as e:
        print(e)
        return 1
    for rank, r in enumerate(found, start=1):
        where = f"sheet {r['sheet']}" if r["sheet"] else f"p{r['page']}"
        old = "  SUPERSEDED" if r["superseded"] else ""
        print(f"\n{rank}. {r['score']:.2f}  {r['file']} {where}  [{r['document_number'] or '-'}]{old}")
        print(f"   {r['section'] or ''}")
        snippet = " ".join(r["content"].split())
        print(f"   {snippet[:300]}{'…' if len(snippet) > 300 else ''}")
    if not found:
        print("No results.")
    return 0


OPTS = {"--filter", "--mode"}

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
