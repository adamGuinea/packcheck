# Ingestion decisions

Why ingestion works the way it does. Each entry says what was decided, why, what else was considered, and when to revisit it. Add a new entry rather than rewriting an old one. If a decision is reversed, mark the old one **Replaced by ING-n**.

## ING-1 Parse with Document Intelligence's layout model, Markdown output (#10)

**Decision.** Every PDF, Word file and image goes through Azure AI Document Intelligence `prebuilt-layout`, asking for Markdown.

**Why.** One service handles everything in the pack: digital PDFs, Word files, image-only scans and phone photos (OCR is built in). Markdown output keeps headings (`#`, `##`) and tables, which chunking relies on, and every piece of text keeps its page number.

**Considered.** Reading files directly with pypdf and python-docx: free, but can't read scans or photos, and loses table structure. The `prebuilt-read` model: cheaper, but text only, no headings or tables.

**Revisit if** per-page cost matters at real-customer volumes.

## ING-2 Cache parse results by file hash (#10)

**Decision.** Each result is saved in `data/cache/parsed/` under the file's SHA-256 (plus model, format and a cache version). An unchanged file is never parsed again unless you pass `--force`.

**Why.** Document Intelligence bills per page (the whole pack is about AUD 0.65 a run), and parsing takes a minute or two. Chunking gets re-run far more often than parsing.

**Note.** Bump `CACHE_VERSION` in `parse.py` if the request changes in a way that changes results.

## ING-3 Read Excel with openpyxl, not Document Intelligence (#11)

**Decision.** `.xlsx` files skip Document Intelligence. `chunk.py` reads them cell by cell.

**Why.** Document Intelligence returns a sheet as one cell per line, so which value belongs to which column is lost. It also returns dates as spreadsheet serial numbers (46523) instead of dates. The Training Matrix, which says who holds which ticket until when, was unusable that way.

**Trade-off.** Two parsers to maintain. The Excel files are still sent to Document Intelligence by `parse.py`, which is harmless. Each sheet counts as one page, so the cost is small.

## ING-4 Chunk by section, never across a page (#11)

**Decision.** Split by heading. Never let a chunk span a page break. A section that carries on gets a "(continued)" heading on the next page.

**Why.** Every answer must cite a page (Gate 1 checks the page). A chunk spanning pages 3–4 can't say which page the quote came from. Headings are also natural topic boundaries.

**Consequence.** Word files are one "page" in Document Intelligence's results, so their citations use the section heading instead (see eval/README.md).

## ING-5 Chunk size: 2,000 characters max, 300 min (#11)

**Decision.** `MAX_CHARS = 2000` (about 500 tokens) and `MIN_CHARS = 300`. Longer sections are split at paragraph or table-row boundaries. Shorter ones are merged into the next section on the same page, or into the previous one if they're last on the page.

**Why.** About one section or a screenful of table rows, which is a passage a person would quote. Small enough that a keyword or vector match points somewhere specific; big enough to hold a rule and its context. Checked against the test set: all 117 evidence strings fall whole inside one chunk.

**Revisit in** #28 (tuning). Long table chunks rank poorly in keyword search (Q040), so smaller table chunks are the first thing to try.

## ING-6 Split tables repeat their header row (#11)

**Decision.** When a table is split across chunks, each part starts with the table's caption and header row.

**Why.** A row of names, ticket codes and dates is meaningless without the column names above it. Rows are never cut in half.

## ING-7 Read metadata from the document, not from the register (#11)

**Decision.** Document number, revision, title and type are pulled out of each document's own text (labelled fields and page headers). The pack's `register.yaml` is never read by ingestion.

**Why.** A real supplier's pack has no register. PackCheck has to work from the files alone. The register is only used to *check* the extraction (all numbers and revisions match).

## ING-8 Chunk byte-identical copies once (#10, #11)

**Decision.** Identical files are parsed and chunked once, under the shortest file name. The other names are stored in the chunk's `copies` field.

**Why.** Duplicates would fill the top 5 with the same text twice, pushing out other evidence. Keeping the names in `copies` means a citation to either file is still recognised as right (the evaluation counts copies and phone photos as the same document).

**Not covered.** Phone photos aren't byte-identical, so they're chunked separately. They're near-duplicates of their originals, and could be collapsed later if they crowd results.

## ING-9 Flag superseded revisions, but don't hide them by default (#12)

**Decision.** A chunk is `superseded` when another document in the pack has the same number and a later revision (only the 2024 SMP, Rev A, today). Search returns everything unless asked for current revisions only (`--current`, filter `superseded eq false`).

**Why.** The old SMP was outranking Rev B on questions about the current plan. Filtering raises recall@5 from 0.74 to 0.77 and date questions to 1.00. But some questions are *about* the old revision (Q069 compares them), and a gap checker should be able to say "you sent us a superseded plan". So the flag is there, and the choice is made per question.

**Open for #14.** Whether /ask searches current revisions first and falls back to all, or passes the flag to the model.

## ING-10 Keyword search first, vectors when embeddings are available (#12)

**Decision.** The index is keyword-only (BM25) for now. No vector field yet.

**Why.** Azure is blocking model deployments on the subscription (#39), so there's no embedding model to call. BM25 needs no model. It gives a working index now and a baseline to measure hybrid search against. The vector field's size depends on which embedding model is used (1,536 numbers for `text-embedding-3-small`). An index of 158 chunks rebuilds in seconds, so adding it later costs nothing.

## ING-11 Microsoft English analyser, no scoring profile (#12)

**Decision.** Searchable text fields use the `en.microsoft` analyser. Scoring is plain BM25.

**Why.** The analyser matches word forms ("isolate" and "isolation"), which suits procedure language. A scoring profile boosting matches in the title, section and document number was tried and made recall@5 *worse* (0.66 against 0.74). Questions mention words that appear in many titles ("procedure", "SWMS"), so boosting titles pulled in the wrong documents.

## ING-12 What gets embedded: a lead line plus the text (#11)

**Decision.** `embedding_text()` puts "Title (Number Rev X). Section: …" in front of the chunk's text.

**Why.** A chunk like a table of training rows doesn't say what document it's from. The lead line puts that into its vector, so "forklift licences in the training matrix" can match it.

**Status.** Written and tested, not used until vectors are added.

## ING-13 Entra ID only (#3, #10)

**Decision.** Every Azure call uses `DefaultAzureCredential` (your `az login` locally, managed identity in Azure). No keys in `.env` or anywhere else. Interactive browser sign-in is excluded, so a missing login fails fast instead of opening a browser.

**Why.** Keys are disabled on every resource (see infra/DECISIONS.md). Nothing secret can leak from the repo or the `.env` file.

## ING-14 Semantic ranker: not yet, and only if it earns it (#12)

**Decision.** The semantic ranker is off. It gets tested once hybrid search works, and only stays if the evaluation shows a clear gain.

**Why.** It's an optional re-ranking step (see docs/how-it-works.md). The Bicep assumed it needed the Basic tier (about USD 75 a month). Microsoft's docs (checked 2026-11-24) now say its free plan, 1,000 queries a month, works on the free tier, though the pricing page disagrees. Untested. If it works on the free tier, the cost question goes away and it's purely "does it improve the score".
