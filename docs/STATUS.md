# Status and handover

Where PackCheck is up to, what's blocked, and what comes next. **Read this first when picking the project up.** Update it whenever an issue closes or something gets blocked or unblocked.

Last updated: 2026-12-02, #43 code done, waiting on a clean Gate 2 rerun (Azure's Grok was overloaded); #38 waiting on the HSE review.

## Where we are

Phase 1 (corpus and ingestion) of three is done, apart from #39 (OpenAI deployments still blocked, worked around with other models). Phase 2 is next. Issues and milestones are on GitHub; each issue has a checklist.

| Issue | What | State |
| --- | --- | --- |
| #1–#9, #35 | Repo, Azure subscription, Bicep, public docs, fictional supplier, synthetic pack, defects, messiness, Q&A set, CI | Done |
| #10 | Upload and parse with Document Intelligence | Done |
| #11 | Chunking with metadata | Done |
| #12 | Search index: keyword, vector and hybrid | Done; semantic ranker left as an experiment for #28 |
| #39 | Azure blocks OpenAI model deployments (error 715-123420) | Still blocked, but **worked around with other providers' models** (below) |
| #13 | Swappable model client (Python `llm/`, .NET `Models/`) | Done |
| #14 | POST /ask with citations | Done |
| #36 | Eval runner for answers (`eval/run_qa.py`) | Done |
| #15 | Gate 1: 20 questions, right page | Closed at 19/20 on the official saved run (`6c07315`), 20/20 on the run before it. Q020 was partial; all citations right. Closed on that, by the user's decision; repeated runs come with #26 |
| #16 | Requirement extraction (`requirements/`) | Done: Queensland Hydro 52 items, MinRes isolation 91 (REQ-9: about a third still step-level). Recall is #17 |
| #17 | Hand-check extracted requirements | Done: hand-made lists (QH 50, MinRes 41) in `eval/requirements/`, scorer `eval/extraction.py`. grok-4.7 recall: QH 98%, MinRes 85% (100% with partial) |
| #18 | Gap checker (`POST /gaps`) | Done: QH 14 Met / 17 Partial / 20 Missing / 1 Expired; MinRes 5 / 46 / 40 / 0. Catches D01, D02, D13, D06, D07 by name. Full defect scoring is Gate 2 (#25) |
| #25 | Gate 2: every planted defect caught | Passed, official saved run on `7f71889`: all 15 defects (13 through a requirement, 2 outside the requirements), none of the 4 decoy, extraction and expiring rows flagged ([gate2.md](gate2.md)). **The rerun after #38 caught 14 of 15**: D12 was missed because the register took the plant register's unsupported "next due" as a renewal (#43) |
| #40 | Document audit pass (`audit/`) | Done (`7f71889`): 23 problems from 39 documents and 8 comparisons, fed into `POST /gaps` (GAP-9) |
| #19 | Expiry register (`expiries/`, `GET /expiries`) | Done: 100 dates from 14 documents (6 expired, 11 expiring, 83 current), every date checked against its document; D01, D06, D08, D11, D12, D15, D16, D17 all right |
| #20 | React app with Entra ID sign-in (`src/web/`) | Done: Vite, React, TypeScript; MSAL sign-in; API requires tokens (AUTH-1 to AUTH-3). Checked end to end: the user signed in, and the Pack screen loaded the expiry summary from the API with the token |
| #21 | Ask screen (`src/web/src/pages/AskPage.tsx`) | Done: question box, answer, citation chips (grouped by document and place, open to show quotes), not-found state. 7 new tests; checked in the browser while signed in (a cited answer, and "Not found in this pack.") |
| #22 | Document viewer (`src/web/src/viewer/`, `GET /documents/{name}`) | Done: PDFs open at the cited page with the cited words highlighted (pdf.js), photos as images, Word and Excel as a download. The API serves only names in the pack (DOC-2) |
| #23 | Gap matrix screen (`src/web/src/pages/GapsPage.tsx`; `/principals`, `/gaps/reports`, `/gaps/runs`) | Done: pick an extracted principal (the user's choice over uploading), opens on the latest saved check, runs a new one in the background with progress, status filter, evidence and pack problems, outside-the-requirements list |
| #24 | Export the gap matrix (`GET /gaps/reports/{document}/export.csv`, `.pdf`; download buttons) | **Done**: CSV safe for spreadsheets, A4 landscape branded PDF with summary, matrix and outside-the-requirements list. PDFsharp pinned at 6.2.4, the last MIT release (PDF-1) |
| #37 | Expiries screen (`/expiries`; `GET /expiries?checkDate=`) | **Done**, checked in the browser: the register as a table with days left and source chips, filters for expired and within 30, 60 or 90 days, and a check date picker (EXP-6, WEB-7) |
| #38 | Phase 2: human review of the pack | **Hand-edit pass done** (SP-7): 10 source documents roughened, defect and Q&A evidence unchanged. Pack re-parsed and re-indexed; retrieval unchanged, Gate 1 19/20, all 79 at 69. Still to do: the HSE person's review (the user arranges it) and their feedback |
| #43 | Gate 2 reliability: register renewals (D12); .NET retry of empty Grok replies | **Code, tests and docs done** (EXP-7, LLM-9), and the fix is applied to the saved register and audit (`--relink`, `--refresh-expiries`). Gate 2 run 8 caught D12, but Azure's Grok was overloaded (19 requirements errored, D02 missed). **Next:** the user says when Azure has settled; rerun Gate 2 (about USD 2), record it, commit with `Closes #43` |
| #41, #42 | Beyond the demo: upload a principal's document (#41); more than one supplier pack (#42) | Not started; no milestone yet. Today both are developer-only: a new principal goes through `sources.yaml` and `python -m requirements`, and only the one synthetic pack is supported |
| #26–#34 | Phase 3: full eval harness, model comparison, deploy, demo | Not started |

## Models in use

Azure still blocks OpenAI deployments (#39), but other providers' models deploy fine on the same Foundry resource. Both were deployed in the portal on 2026-11-24 and are now in Bicep (INF-11).

| Job | Deployment | Provider | Notes |
| --- | --- | --- | --- |
| Chat | `grok-4.7` | xAI | Reasoning model. About USD 2 / 6 per million tokens in / out: about 1 US cent per question. Global deployment. |
| Embeddings | `embed-v-4-0` | Cohere | 1,536 dimensions. Embedding the pack costs a fraction of a cent. Global deployment. |

Three cheaper Grok models are also deployed for comparison (`grok-4-1-fast-reasoning`, `grok-4-1-fast-non-reasoning`, `grok-4-20-non-reasoning`). On /ask all three scored far below grok-4.7 (44 to 53 of 79, against 68), so grok-4.7 stays. For extraction, `grok-4-1-fast-reasoning` was close to grok-4.7 at a twentieth of the cost: see [model-comparison.md](model-comparison.md).

All of them are called through Azure's OpenAI-compatible v1 API with an Entra token, from Python (`llm/`) and .NET (`IChatClient`, `IEmbeddingGenerator`), with every call's tokens and latency logged (LLM-1 to LLM-7). Switching to GPT later is a `.env` change. Live calls to both are tested from both sides, and Grok handles strict JSON-schema output.

## Retrieval scores (#12)

`uv run python eval/retrieval.py --compare`, top 5 results, recall@5 / hit@5:

| Search | All 69 answerable | Gate 1 subset (17) |
| --- | --- | --- |
| Keyword (BM25) | 0.74 / 0.83 | 0.75 / 0.88 |
| Vector | 0.90 / 0.96 | 0.79 / 0.88 |
| **Hybrid (default)** | **0.90 / 0.96** | **0.89 / 0.94** |

Vector search fixed most of the wording misses ("forklift" against "LF", "mobile number"). What's still missed (`--mode hybrid --misses`) is mostly not a search problem:

- **"Which SWMS is missing a sign-on?" (Q065), "what expires in the next 60 days?" (Q050).** These need every SWMS or a date filter, not the 5 best passages. For /ask (#14) and the gap checker (#18).
- **The superseded SMP outranking Rev B** (Q060). Prefer current revisions in /ask (ING-9, decision for #14).
- **Some people questions rank the right file 6th or lower** (Q037, Q039, Q041). The semantic ranker (ING-14) or a bigger k for /ask are the things to try.

## What's next

1. **The rest of Phase 2** (Gate 2 passed; #20 to #25, #37 and #40 closed): #38 (the HSE person's review of the pack; the hand-edit pass is done) and #43 (fixed and documented; needs a clean Gate 2 rerun, see below). **To finish #43:** the register and audit in `data/cache/` already have the fix, so don't rebuild them. Start the API from the current code (an API started before 2 December lacks the retry and the 5-minute timeout; `--api http://localhost:<port>` points Gate 2 at another port), then run `uv run python eval/gate2.py` (about USD 2). If it passes, add it to [gate2.md](gate2.md) as run 9 and close #43. To rerun Gate 2 from scratch: build the audit (`uv run python -m audit`, after `uv run python -m expiries`), start the API, then `uv run python eval/gate2.py` (about USD 3 in all; Azure sent empty Grok replies in bursts on 30 Nov and 1 Dec 2026, and the Python client now waits and retries them, LLM-9). Gap reports from `POST /gaps` go to `data/cache/gaps/` when saved by hand (not committed: they quote the requirements). The checker reads the extracted requirements in `data/cache/requirements/` (grok-4.7, prompt v4), rebuilt with `uv run python -m requirements` if missing (about USD 2 for both documents). It isn't committed (REQ-4), and extraction is a Python step for now (REQ-1). Gate 2 should check whether it catches what /ask missed: a blank signature (Q066, caught as D13), a SWMS that's listed but missing (Q061), an inspection with no certificate (Q051), and a plan that contradicts itself (Q060).

**Latest scores** (2026-11-26, Grok 4.7 answering and judging; only the last Gate 1 figure is a saved run):

| | Gate 1 (20) | Other 59 | All 79 |
| --- | --- | --- | --- |
| Prompt after #14 | 13 | 46 | 59 |
| Prompt with ASK-9 | **20** | **48** | **68** |
| Prompt with ASK-9, official saved run (`6c07315`) | **19** | not run | not run |

After the #38 roughening (2026-11-30, same prompt, not a saved official run): Gate 1 19, other 59 50, all 79 69.

Expect about ±2 between runs. All unanswerable questions were declined in every run.

Also open, any time: **#38**'s HSE review (no Azure needed), and the user's **Billing support request for #39** (still worth sending, so the planned GPT models can be compared in #27).

## Open questions

- **Semantic ranker:** does the free Search tier accept the free plan, and does it help on top of hybrid? Free to try; it changes the live Search service, so it needs the user's go-ahead. (ING-14)
- **Bicep vs portal:** a Bicep deployment would pin the Grok and Cohere model versions (`NoAutoUpgrade`); the portal left them on auto-upgrade. Not applied yet; harmless either way.

## Where things are documented

| Topic | File |
| --- | --- |
| How the whole thing works, plus a glossary | [how-it-works.md](how-it-works.md) |
| Gate 1: results, what failed and why | [gate1.md](gate1.md) |
| Cheaper Grok models against grok-4.7 (first pass for #27) | [model-comparison.md](model-comparison.md) |
| Ingestion: parse, chunk, embed, index, search | [ingestion/README.md](../ingestion/README.md), [DECISIONS.md](../ingestion/DECISIONS.md) |
| Model client (Python and .NET) | [llm/README.md](../llm/README.md), [DECISIONS.md](../llm/DECISIONS.md) |
| Requirement extraction from principal documents | [requirements/README.md](../requirements/README.md), [DECISIONS.md](../requirements/DECISIONS.md) |
| Test data, retrieval and answer scoring | [eval/README.md](../eval/README.md), [DECISIONS.md](../eval/DECISIONS.md) |
| Azure resources and models | [infra/README.md](../infra/README.md), [DECISIONS.md](../infra/DECISIONS.md) |
| The synthetic pack | [tools/synthpack/README.md](../tools/synthpack/README.md), [DECISIONS.md](../tools/synthpack/DECISIONS.md) |
| The fictional supplier's people and numbers | [supplier-profile.md](supplier-profile.md) |
| The .NET API and POST /ask | [src/api/README.md](../src/api/README.md), [DECISIONS.md](../src/api/DECISIONS.md) |
| Setup and every command | [README.md](../README.md) |

## Working on it

- **Issue by issue.** "Start #N" means work on that issue. "Commit and close #N" means commit straight to `main` (no branches or PRs), push, tick the issue's checklist, comment with results and close it. Only commit when asked.
- **When closing an issue,** update this file, and add a decision entry to the relevant `DECISIONS.md` for any choice a future reader would ask "why?" about.
- `uv` may not be on the PATH in agent shells. Use `.venv/bin/uv`.
- Before committing: `uv run ruff check . && uv run ruff format --check . && uv run pytest`, and `dotnet test` in `src/api` if .NET changed.
- `data/cache/` (parse results, chunks, embeddings) is gitignored. A fresh clone has to parse again (about AUD 0.65) and re-embed (under a cent). It needs `az login` and `.env`.
- Model calls cost money (cents, but they add up over eval runs). The budget alert `packcheck-monthly` is set at 30 a month.
