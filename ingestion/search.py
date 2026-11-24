"""Search the index and eyeball the top results for a question (#12).

    uv run python -m ingestion.search "Who holds a dogging licence?"
    uv run python -m ingestion.search --filter "doc_type eq 'swms'" "What PPE is needed for flushing?"
    uv run python -m ingestion.search --current "..."     # current revisions only

Keyword (BM25) only for now. Hybrid (keyword + vector) and semantic ranking
follow once an embedding model can be deployed (#39) and the Search tier
allows the semantic ranker.
"""

from __future__ import annotations

import sys

from ingestion.config import SearchSettings, SettingsError, credential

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


def client():
    from azure.search.documents import SearchClient

    settings = SearchSettings.load()
    return SearchClient(settings.endpoint, settings.index, credential())


def search(search_client, question: str, top: int = 5, filter: str | None = None):
    """The top chunks for a question, best first, each with its BM25 score as `score`."""
    results = search_client.search(
        search_text=question,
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
    words = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] not in OPTS)]
    if not words:
        print(__doc__)
        return 1
    try:
        found = search(client(), " ".join(words), filter=filter)
    except SettingsError as e:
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


OPTS = {"--filter"}

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
