# Requirement extraction

Turns a principal contractor's health, safety and environment document into a checklist: one item per thing the supplier must do or show (#16). The gap checker (#18) then takes each item, searches the supplier's pack for evidence, and marks it Met / Partial / Missing / Expired.

Why it's built this way: [DECISIONS.md](DECISIONS.md).

## Running it

The principal documents are downloaded, not committed (copyright). Fetch them first:

```bash
uv run python tools/fetch_public.py
```

```bash
uv run python -m requirements
```

```bash
uv run python -m requirements qh-hs-gui-001
```

```bash
uv run python -m requirements --force
```

With no arguments it extracts both principal documents. Name an id from `data/public/sources.yaml` to extract one. A document that's already been extracted isn't redone unless you pass `--force`.

It needs the same `.env` as ingestion (Document Intelligence) and the model client (the chat model). Each document is parsed once by Document Intelligence and cached, like the pack.

**Cost and time.** Parsing is about USD 10 per 1,000 pages, once per document (about USD 0.50 for both). Extraction, per run (Grok reasons a lot, so most of the cost is output tokens):

| Document | Cost | Time |
| --- | --- | --- |
| Queensland Hydro, 13 pages | about USD 0.40 | about 5 minutes |
| MinRes isolation, 35 pages | about USD 1.50 | about 17 minutes |

## The two principal documents

| Id | Document | Pages | Prefix |
| --- | --- | --- | --- |
| `qh-hs-gui-001` | Queensland Hydro, Contractor Health and Safety Prequalification (HS-GUI-0001). The supplier is applying under this one. | 13 | `QH` |
| `minres-isolation` | MinRes, Isolation and Tagging Procedure | 35 | `MR-ISO` |

Why these two: REQ-2.

## How it works

1. **Parse.** Document Intelligence turns the PDF into Markdown, page by page (tables kept). The header, footer and page-number markers are removed.
2. **Read in windows.** The model reads three pages at a time, with the page before and after as context for text that runs across a page break (REQ-3). It replies against a strict JSON schema.
3. **Check.** For each item, the code looks for its quote in the pages (ignoring case, spaces and dash style). The page is taken from where the quote is found (REQ-6). An item quoted from the page before the window is dropped, because the previous window took it (REQ-5). Exact repeats are dropped.
4. **Number.** Items are numbered in page order: `QH-001`, `QH-002`, ...
5. **Save** to `data/cache/requirements/<id>.json`. It's not committed, because it quotes a copyrighted document (REQ-4).

## What an item looks like

```json
{
  "id": "QH-015",
  "text": "Have a permit to work system (e.g. for hot works or excavations).",
  "section": "Section 2 - Health and Safety System Questions",
  "category": "Permits to work",
  "condition": "",
  "evidence": [
    "Permit to work procedure",
    "Examples of completed high risk permits for each type of permit the company uses"
  ],
  "quote": "Does your company have a permit to work system (e.g. for hot works or excavations)?",
  "page": 4,
  "quote_verified": true
}
```

| Field | Meaning |
| --- | --- |
| `id` | Prefix and number, in page order. Stable only while the document and prompt don't change. |
| `text` | The requirement, as an instruction to the supplier, readable on its own. |
| `section` | The heading it's under. Use this for scope set once per section (for example, which contractor category answers which section). |
| `category` | One of a fixed list: the defect areas in `eval/defects.csv`, plus a few more (REQ-7). |
| `condition` | When it applies, if the item itself says so ("if you provide mobile plant operators"). Empty means always. |
| `evidence` | The kinds of document that would show it's met, from the principal's examples where it gives them. |
| `quote`, `page` | Verbatim words from the principal's document, and the page they're on. |
| `quote_verified` | Whether the quote was found in the document. `false` means check it by hand. |

The file also records the source (with its SHA-256), the model, the prompt version, token counts and a summary (counts by category, conditional items, unverified quotes).

## Results so far

Prompt v4, 2026-11-26, Grok 4.7:

| Document | Items | Conditional | Unverified quotes | Mostly |
| --- | --- | --- | --- | --- |
| Queensland Hydro | 52 | 22 | 3 | One per questionnaire question; 16 heavy vehicle items, all conditional |
| MinRes isolation | 91 | 39 | 1 | 61 isolation, 22 training and competency |

How the prompt got there:
- duplicates at page breaks (REQ-5)
- evidence examples split into items, and conditions applied unevenly (REQ-8)
- 315 step-by-step items from the MinRes procedure (REQ-9)

**Recall against the hand-made lists (#17, EV-16, EV-17), grok-4.7 judging:**

| Extraction | Queensland Hydro (50) | MinRes isolation (41) |
| --- | --- | --- |
| `grok-4.7` | 49 found (98%), 49 with partial | 35 found (85%), all 41 with partial; 16 of 91 items unmatched |
| `grok-4-1-fast-reasoning` | 47 (94%), 48 with partial | 27 (66%), 40 with partial; 15 of 87 unmatched |
| `grok-4-1-fast-non-reasoning` | 47 (94%), 49 with partial | not run |
| `grok-4-20-non-reasoning` | 43 (86%), 48 with partial | not run |

- **Queensland Hydro:** the one miss for grok-4.7 is the Section 3 "record environmental hazards and risks" question, which it folded into the Section 2 one.
- **MinRes:** three items were added to the hand-made list after the first run, from what the extractor found (H-MR-39 to 41). The partials are mostly a missing detail, such as a lock register for every lock, not just re-issues.
- **The cheaper model on MinRes:** grok-4-1-fast-reasoning drops from 85% to 66% on the long procedure, though it's fine on the questionnaire. So extraction stays on grok-4.7 (LLM-8).

## Known limits

- **Recall isn't measured yet.** That's #17: list both documents' requirements by hand and score the extractor against them.
- **The MinRes items are still partly step-level.** About a third are rules for the work on the day rather than things a pack can show (REQ-9). #17 decides the right level of detail.
- **Item ids aren't stable across runs.** Running again can split or merge an item and renumber everything after it. Anything that refers to a requirement by id (#17's hand list, the gap matrix) should be matched by text and page, or keep one saved extraction.
- **Runs vary.** The same prompt can give a few more or fewer items, as with /ask (EV-10).
