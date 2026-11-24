# Ingestion

Turns the supplier pack into searchable, citable chunks in Azure AI Search. Python, run from the repo root with `uv run`. New to RAG? Read [docs/how-it-works.md](../docs/how-it-works.md) first. Why things are the way they are: [DECISIONS.md](DECISIONS.md).

## The steps, in order

```bash
uv run python -m ingestion.upload    # 1. pack files -> blob storage
uv run python -m ingestion.parse     # 2. Document Intelligence -> data/cache/parsed/
uv run python -m ingestion.chunk     # 3. parsed results -> data/cache/chunks.jsonl
uv run python -m ingestion.index     # 4. chunks -> the AI Search index
uv run python -m ingestion.search "Who holds a dogging licence?"   # look at the top 5
uv run python eval/retrieval.py      # score retrieval on the test set
```

Every step can be re-run safely. Each one skips work that's already done or replaces its own output.

All of them need `az login` and a filled-in `.env` (copy `.env.example`; the values come from the Bicep deployment outputs). Except for `chunk`, which works from the local cache.

## Modules

| File | What it does | Reads | Writes |
| --- | --- | --- | --- |
| `config.py` | Settings from `.env`, the Entra ID credential, the list of pack files. | `.env` | — |
| `upload.py` | Uploads pack files to the `pack` blob container. Skips files already there (by MD5). Reports blobs that aren't in the pack but doesn't delete them. | `data/synthetic/` | blob container |
| `parse.py` | Runs Document Intelligence's `prebuilt-layout` model with Markdown output on each file. Caches each result by the file's SHA-256, so an unchanged file is never billed twice. Prints a report flagging failures, thin text and low OCR confidence, and checks the test set's evidence survived OCR in the scans. | pack files | `data/cache/parsed/*.json`, `manifest.json` |
| `chunk.py` | Splits each parsed document into chunks and extracts metadata (below). Checks that every evidence string in the test set sits whole inside one chunk. | parse cache, `.xlsx` files directly | `data/cache/chunks.jsonl` |
| `index.py` | Creates or updates the `packcheck-chunks` index and uploads the chunks. Removes chunks that are no longer produced. `--recreate` deletes and rebuilds (needed when a field's type changes). | `chunks.jsonl` | the Search index |
| `search.py` | Prints the top 5 chunks for a question. `--current` limits it to current revisions; `--filter "<OData>"` adds any filter, e.g. `--filter "doc_type eq 'swms'"`. The `search()` function is what the evaluation (and later the API) uses. | the Search index | — |

`data/cache/` is gitignored. Re-parsing the whole pack costs about AUD 0.65 (48 pages).

## How chunking works

- **Word and PDF** (from Document Intelligence's Markdown):
  - Split by section heading. Never split across a page break, so every chunk cites exactly one page.
  - A section longer than 2,000 characters is split at paragraph or table-row boundaries. A split table repeats its header row in every part.
  - Sections under 300 characters are merged with their neighbour on the same page.
  - A section that carries on over a page gets a "(continued)" heading on the new page.
- **Excel** is read directly with openpyxl. Each sheet is a "page". Chunks hold whole rows under the sheet's header row.
- **Word files are a single "page"** to Document Intelligence, so citations into them use the section heading instead of a page number.
- **Byte-identical copies** (e.g. `WorkCover COC (1).pdf`) are chunked once, under the shortest file name. The other names are listed in `copies`.

Result today: 42 files → 40 distinct documents → 158 chunks (median 618 characters, max 1,994). All 117 test-set evidence strings sit whole inside one chunk.

## What each chunk holds

One JSON object per line in `chunks.jsonl`. The index stores the same fields, with `text` renamed `content`.

| Field | Example | Notes |
| --- | --- | --- |
| `id` | `050b04d1b05da729-000` | First 16 characters of the file's SHA-256, then the chunk number. Stable while the file is unchanged. |
| `file` | `COC Public Liability 26-27.pdf` | What the citation points at. |
| `copies` | `["WorkCover COC (1).pdf"]` | Other file names with identical bytes. |
| `document_number` | `IVH-HSE-PLN-001` | Read from the document: a labelled "Document No.", else a code in the page header. |
| `title`, `doc_type` | `Safety Management Plan`, `plan` | Type from keywords in the title, then the number's type code. |
| `revision` | `B` | From "Rev" or "Version" in the document, page headers first. |
| `superseded` | `true` | Another document in the pack has the same number at a later revision. |
| `page`, `sheet` | `2`, `Matrix` | Page for PDFs (Word is always 1), sheet name for Excel. |
| `section` | `Safety Management Plan > 5 Training` | Heading path. |
| `dates` | `["2027-01-18"]` | Every date found in the chunk's text (day/month/year, ISO and "18 January 2027" forms). Filterable, for expiry checks. |
| `ocr` | `true` | The text came from OCR: an image file, or a PDF with no text layer. |
| `parser` | `document-intelligence` or `openpyxl` | |
| `sha256`, `chunk` | | Source file hash and the chunk's position in it. |
| `text` | | The passage itself. |

`embedding_text()` in `chunk.py` is what will be turned into a vector: a lead line with the title, number, revision and section, then the text. It's not used yet.

## Search today

Keyword (BM25) only, with Microsoft's English analyser. Vectors and hybrid search are the second half of #12, waiting on an embedding model (#39). Current scores are in [docs/STATUS.md](../docs/STATUS.md).

## Tests

`tests/test_ingestion.py` (parse), `tests/test_chunk.py` (chunking, on two saved Document Intelligence results in `tests/fixtures/parsed/` plus the real Training Matrix), `tests/test_index.py` (index schema, superseded revisions, retrieval scoring). None of them call Azure.
