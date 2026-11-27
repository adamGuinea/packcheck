# Evaluation

Test data and results for PackCheck. Every change to chunking, prompts or models is scored against the files here.

## Check date

**All expected answers are as of 1 February 2027.** The check date is the "as of" date for a compliance check: a certificate is Met or Expired depending on the day you ask. It is fixed so that the expected answers never drift, and it lines up with the pack's story (the HSE minutes set a 12 February 2027 deadline for the Queensland Hydro prequalification pack).

The check date is set in `tools/synthpack/register.yaml` and `tools/synthpack/defects.yaml`, and the build refuses to run if they disagree.

## defects.csv

The seeded defects in the synthetic pack (`data/synthetic/`), and the expected result for each. **Generated** by `tools/synthpack/build.py` from `tools/synthpack/defects.yaml`. Edit the YAML, never the CSV.

| Column | Meaning |
| --- | --- |
| `id` | D01, D02, ... |
| `kind` | `defect`: a gap the gap matrix must flag. `expiring`: current, but must appear in the expiry register. `extraction`: current, but the evidence is hard to read (tests OCR). `decoy`: looks like a gap but isn't; flagging it is a false positive. |
| `document_number`, `title`, `file` | The document in the pack. A `Missing` defect names the document that should be there. |
| `page` | Page of the evidence, for PDFs. Blank for Word and Excel files (Document Intelligence returns a Word file as one page and an Excel workbook as one page per sheet, so location is what matters there) and for defects that are an absence. |
| `location` | Where in the document, in words: section, sheet and row. |
| `area` | The kind of requirement affected, to map onto a principal's requirements once they are extracted (#16, #17). |
| `expected_status` | Met, Partial, Missing or Expired, as of the check date. |
| `evidence` | Text on the page that proves it, where there is some. |
| `ocr` | `yes` when the file is an image-only scan (#8), so the evidence is only readable through OCR. |
| `note` | What is wrong, in one line. |
| `planted_by` | The issue that plants it. D08 is planted by #8 (scanning). |

### What's in it

| Kind | Count | Expected statuses |
| --- | --- | --- |
| defect | 15 | 6 Expired, 8 Partial, 1 Missing |
| expiring | 1 | Met, and flagged in the expiry register |
| extraction | 1 | Met, read from a scan |
| decoy | 2 | Met, and must not be flagged |

Several defects need more than one document to spot. For example, D07 (the isolation SWMS contradicts the isolation procedure), D12 (the plant register claims a crane inspection that has no certificate) and D19 (audit actions look open until you read the committee minutes).

### Clean baseline

`build.py --clean` builds the same pack with no defects into `data/cache/clean-pack/` (not committed). A gap check on it should flag none of the seeded defects, which gives a false-positive baseline.

## qa.jsonl

The golden Q&A set: 79 questions about the seeded pack, each with its expected answer and sources. **Generated** by `eval/build_qa.py` from `eval/qa.yaml`. Edit the YAML, never the JSONL.

```bash
uv run python eval/build_qa.py
```

The build reads the **built** pack in `data/synthetic/` roughly the way a parser would, so rebuild the pack first if its sources changed. It refuses to write `qa.jsonl` unless:

- every evidence string appears in its source file (PDF page numbers are worked out from it)
- every `absent` term of an unanswerable question appears nowhere in the pack, so "not found" really is the right answer
- the Gate 1 subset has exactly 20 questions, 3 of them unanswerable

| Category | Count | What it tests |
| --- | --- | --- |
| lookup | 34 | A fact from one document: limits, rules, thresholds, numbers |
| people | 13 | Who holds which ticket, who is assigned or signed on |
| date | 11 | Expiry and review dates, judged against the check date |
| cross_doc | 11 | Answers that need two or more documents, including contradictions |
| unanswerable | 10 | Expected answer: "Not found in this pack." |

Each row has `id`, `category`, `question`, `answer`, `answerable`, `sources` (file, document number, page for PDFs, location, evidence, and `ocr`: true when the file is an image-only scan), `defects` (the seeded defects it touches; 24 questions touch all 19), and `gate1`.

**Scoring.** `answer` holds the facts a correct answer must contain; an LLM judge compares against it. `evidence` supports retrieval recall@5: a retrieved chunk counts as correct if it contains the evidence text. Pages for Word and Excel sources stay blank: Document Intelligence (#10) returns a Word file as a single page and an Excel workbook as one page per sheet, so citations into Word files point to a section heading instead.

**Scanned files.** Seven PDFs in the pack are image-only scans (#8). The validator checks their evidence against the same document rendered digitally, which is what a perfect OCR pass would read, and marks those sources `"ocr": true`. If a question about a scan fails, look at OCR quality before blaming retrieval or the prompt. The phone photos and exact copies are duplicates, so they are never the only source of an answer; citing a duplicate instead of the original should count as correct.

**Gate 1** (#15) uses the 20 questions marked `"gate1": true`. The subset is fixed so the gate means the same thing on every run.

## retrieval.py

Scores search on its own, before any model is involved (#12). Each answerable question goes through `ingestion.search`, and the top k chunks are checked against its evidence strings.

```bash
uv run python eval/retrieval.py                  # all 69 answerable questions, k=5, hybrid search
uv run python eval/retrieval.py --compare        # keyword, vector and hybrid side by side
uv run python eval/retrieval.py --mode vector    # one mode: keyword | vector | hybrid
uv run python eval/retrieval.py --gate1 --misses # the Gate 1 subset, listing what was missed
uv run python eval/retrieval.py --current        # current revisions only
uv run python eval/retrieval.py --k 10
```

The questions are embedded in one batch per run (a fraction of a cent). `--misses` lists the misses for the last mode shown.

- An evidence string counts as **found** when a retrieved chunk *from the right file* contains it. Whitespace, case and dash style are ignored.
- The **right file** is the source file, a byte-identical copy of it (the chunk's `copies`), or a phone photo of it (`tools/synthpack/mess.yaml`).
- **recall@k**: the share of a question's evidence strings found, averaged over questions. **hit@k**: the share of questions with at least one found.
- Unanswerable questions have no evidence, so they're skipped. Declining them correctly is checked by answer scoring (#36).

It needs the Search index to be loaded (`ingestion.index`) and the embedding settings in `.env`. Latest scores are in [docs/STATUS.md](../docs/STATUS.md). Why it scores this way: [DECISIONS.md](DECISIONS.md).

## run_qa.py

Scores POST /ask end to end (#36): the answer, the citation, and "not found". Start the API first; it reads the same `.env`.

```bash
dotnet run --project src/api/PackCheck.Api      # in another terminal
uv run python eval/run_qa.py --gate1            # the fixed Gate 1 subset (20 questions); writes eval/results/
uv run python eval/run_qa.py --ids Q002,Q048    # chosen questions
uv run python eval/run_qa.py --category date    # one category
uv run python eval/run_qa.py --all              # all 79
uv run python eval/run_qa.py --gate1 --no-save  # score without writing a results file
uv run python eval/run_qa.py --all --workers 2  # two questions at a time, for a model with a low rate limit
uv run python eval/run_qa.py --gate1 --no-judge # skip the judge: citations and "not found" only
```

How each question is scored:

| Check | Rule |
| --- | --- |
| **Answer** | An LLM judge compares the answer with `answer` in qa.jsonl, the facts a correct answer must contain. It returns correct, partial (a key fact missing, nothing wrong) or incorrect (something wrong or contradicting), and lists what's missing or wrong. |
| **Citation** | At least one citation points at a source file and, for a PDF source, the right page. A byte-identical copy or a phone photo of the page counts. Word and Excel sources are matched by file (they're cited by section or sheet). |
| **Not found** | An unanswerable question must come back exactly "Not found in this pack." An answerable one that does is "wrongly declined". |
| **Pass** | Answerable: correct *and* a right citation. Unanswerable: declined. Partial is not a pass. |

It also reports unverified quotes (a citation's quote not found in its passage) and whether a source file was among the retrieved passages, to tell retrieval misses from answer mistakes. Tokens and latency are reported for /ask and the judge separately. The exit code is 0 only when every question passes, so a gate can check it.

Each saved run is one file in `results/`, `<date>-<commit>-<subset>.json` (with `-dirty` when there were uncommitted changes). It holds the run (time, subset, question ids, git commit, check date, the chat, embedding and judge deployments), the summary, and every question's /ask response, judge verdict and score. Files are never overwritten. Why it's scored this way: [DECISIONS.md](DECISIONS.md) (EV-11 to EV-14).

## requirements/ and extraction.py

Hand-made lists of what each principal document asks of a contractor (#17), and a scorer for the requirement extractor (#16) against them.

| File | Items | What it is |
| --- | --- | --- |
| `requirements/qh-hs-gui-001.yaml` | 50 | Queensland Hydro's prequal guide: one item per question or required document |
| `requirements/minres-isolation.yaml` | 41 | MinRes isolation procedure, at the level a contractor's documents could show (REQ-9) |

Each item has an id, the page it starts on, where it is in the document, the requirement in our own words, a category and any condition. They're in our own words with page references and no long quotes, so they can be committed (REQ-4). They're YAML rather than the JSON #17 first named, because they're edited by hand. How they were made, and what still needs a person: EV-16.

```bash
uv run python eval/extraction.py                         # both documents, using data/cache/requirements/<id>.json
uv run python eval/extraction.py qh-hs-gui-001 --extracted data/cache/requirements/<model>/qh-hs-gui-001.json
uv run python eval/extraction.py --judge grok-4-1-fast-reasoning --no-save
```

For each page of the hand-made list, a judge model (the configured chat model, or `--judge`) sees that page's hand-made items and every extracted item with its evidence, and marks each hand-made item found, partial or missing, naming the extracted items that state it (EV-17).

- **Recall** is found out of all hand-made items, with and without partials.
- **Unmatched** are extracted items no hand-made item was matched to: finer detail, requirements the hand-made list leaves out, or things that aren't requirements. The judge doesn't always name every item that covers part of a requirement, so treat this as an upper bound and read the list.

Results go to `results/<date>-<commit>-extraction-<document>-<extraction model>.json`. Scoring both documents costs about USD 0.65 with grok-4.7 judging.

## gate2.py

Gate 2 (#25): does the gap checker flag every planted defect, and nothing it shouldn't? Start the API first.

```bash
uv run python eval/gate2.py                                          # gap check Queensland Hydro (about 8 min, USD 1), then score
uv run python eval/gate2.py --document minres-isolation
uv run python eval/gate2.py --report data/cache/gaps/qh-hs-gui-001.json --no-save   # score a saved gap report
```

One judge call per row of `defects.csv` decides whether any requirement covers it (in scope), and whether a finding or a problem found in the pack (the document audit and expiry register) identifies it (EV-18, EV-20). Defects come out caught through a requirement, caught outside the requirements, or missed. Decoy, extraction and expiring rows come out as a false positive or correctly left. It passes with no misses and no false positives (exit code 0). Findings that aren't Met and match no defect are listed for a person to review. Results go to `results/<date>-<commit>-gate2-<document>.json`, without the requirement text (REQ-4). Scoring costs about USD 0.40. Results and what to tune: [docs/gate2.md](../docs/gate2.md).

## expiry_register.py

Checks the expiry register (#19) with no model calls (EV-19): every item's quote is in its document with its printed date in the quote, and the dated planted defects have the right status at the check date (D01, D06, D12, D15, D16, D17 expired, D11 expiring, D08 current). Exit code 0 when both pass.

```bash
uv run python -m expiries                 # build the register first (about USD 0.30)
uv run python eval/expiry_register.py
```

## Still to come
- The full harness (#26): every question, trends over time, model comparison (#27)
