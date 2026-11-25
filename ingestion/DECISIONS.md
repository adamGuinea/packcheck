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

**Settled in #14** (ASK-1 in src/api/DECISIONS.md): /ask searches all revisions and marks superseded passages for the model. Filtering never improved recall.

## ING-10 Keyword search first, vectors when embeddings are available (#12) — **Replaced by ING-15**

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

## ING-15 Vectors from Cohere embed v4 while OpenAI models are blocked (#12, #39)

**Decision.** Chunks and questions are embedded with Cohere's `embed-v-4-0` (deployment `embed-v-4-0`, GlobalStandard), at its default 1,536 dimensions. The index has a `content_vector` field (HNSW, cosine similarity).

**Why.** Azure still blocks OpenAI deployments (#39), but a Cohere model deployed fine on the same Foundry resource. It's an ordinary deployment of a different provider's model, not a way around the block. Cohere embed v4 is a current, strong embedding model. Embedding the whole pack costs a fraction of a cent. 1,536 is its default and the same size as `text-embedding-3-small`, so swapping back later needs no other change.

**Trade-off.** Global deployment: requests may be processed outside Australia. Fine for the fictional pack; a real customer would need a regional embedding deployment.

**Revisit when** #39 unblocks: compare `text-embedding-3-small` on the same test set and keep the better one. Changing model or dimensions needs `ingestion.index --recreate`.

## ING-16 Every model through Azure's OpenAI-compatible v1 API (#12)

**Decision.** Embeddings (and, for #13, chat) are called through `<endpoint>/openai/v1/` with the `openai` Python package and an Entra token. The deployment name picks the model, whatever the provider.

**Why.** The one endpoint serves OpenAI, xAI (Grok) and Cohere models on our resource, so one client covers all of them. That's the swappable-model idea of #13 for free. Tested keyless with both Grok and Cohere. It passes Cohere's extra settings (`input_type`, `dimensions`) through.

**Considered.** Azure's separate Model Inference API (`/models/...`): also works, but needs another SDK and does nothing extra for us.

## ING-17 Plain embeddings, without Cohere's question/document types (#12)

**Decision.** `AZURE_OPENAI_EMBEDDING_INPUT_TYPE=false`: questions and chunks are embedded the same way.

**Why.** Cohere models can embed a question and a passage differently (`input_type` query or document), which is meant to help search. Measured on the 69 answerable questions (recall@5 / hit@5):

| Embeddings | vector | hybrid |
| --- | --- | --- |
| With input types | 0.91 / 0.94 | 0.87 / 0.90 |
| Plain | 0.90 / 0.96 | 0.90 / 0.96 |

No real gain (one question is about 0.015), and plain works the same for any model, including OpenAI's, which don't have the setting. The switch stays in case a future model or test set says otherwise. Vectors are cached separately for each setting.

## ING-18 Hybrid search is the default (#12)

**Decision.** `ingestion.search` and the evaluation default to hybrid: BM25 and vector results merged by reciprocal rank fusion, each side contributing its top 50 (`HYBRID_K`). Keyword and vector stay available (`--mode`).

**Why.** Measured with plain embeddings, recall@5 / hit@5:

| Search | All 69 answerable | Gate 1 subset (17) |
| --- | --- | --- |
| Keyword | 0.74 / 0.83 | 0.75 / 0.88 |
| Vector | 0.90 / 0.96 | 0.79 / 0.88 |
| Hybrid | 0.90 / 0.96 | 0.89 / 0.94 |

Vector search fixed most of the wording misses ("forklift" against "LF", "mobile number"). Hybrid ties it on the full set and does clearly better on the Gate 1 questions. It also keeps exact matching for document numbers, licence numbers and names, which compliance questions use a lot and the test set may under-represent. It's the standard setup for this kind of search.

**What's still missed** is mostly not a search problem. "Which SWMS is missing a sign-on?" (Q065) and "what expires in the next 60 days?" (Q050) need every SWMS or a date filter, not the 5 best passages. That's for /ask (#14) and the gap checker (#18). Some people questions still rank the right file 6th or lower, which is where the semantic ranker (ING-14) would be the next thing to try.

## ING-19 Cache chunk vectors by text (#12)

**Decision.** Vectors are saved in `data/cache/embeddings/<deployment>-<dimensions>-<plain|typed>.jsonl`, keyed by a hash of the exact text embedded.

**Why.** Re-indexing (after any chunking change) only embeds chunks whose text changed. The cost is tiny, but it makes indexing fast and repeatable. Keying by text, not chunk id, means identical texts are embedded once, and a changed lead line (title, section) correctly triggers a new embedding.
