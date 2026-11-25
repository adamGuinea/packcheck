# Status and handover

Where PackCheck is up to, what's blocked, and what comes next. **Read this first when picking the project up.** Update it whenever an issue closes or something gets blocked or unblocked.

Last updated: 2026-11-25, #14 POST /ask done.

## Where we are

Phase 1 (corpus and ingestion) of three. Issues and milestones are on GitHub; each issue has a checklist.

| Issue | What | State |
| --- | --- | --- |
| #1–#9, #35 | Repo, Azure subscription, Bicep, public docs, fictional supplier, synthetic pack, defects, messiness, Q&A set, CI | Done |
| #10 | Upload and parse with Document Intelligence | Done |
| #11 | Chunking with metadata | Done |
| #12 | Search index: keyword, vector and hybrid | Done; semantic ranker left as an experiment for #28 |
| #39 | Azure blocks OpenAI model deployments (error 715-123420) | Still blocked, but **worked around with other providers' models** (below) |
| #13 | Swappable model client (Python `llm/`, .NET `Models/`) | Done |
| #14 | POST /ask with citations | Done |
| **#36** | **Minimal eval runner (answers)** | **Next** |
| #15 | Gate 1: 20 questions, right page | Needs #14 and #36 |
| #16–#25, #37, #38 | Phase 2: requirements, gap checker, expiries, React app | Not started |
| #26–#34 | Phase 3: full eval harness, model comparison, deploy, demo | Not started |

## Models in use

Azure still blocks OpenAI deployments (#39), but other providers' models deploy fine on the same Foundry resource. Both were deployed in the portal on 2026-11-24 and are now in Bicep (INF-11).

| Job | Deployment | Provider | Notes |
| --- | --- | --- | --- |
| Chat | `grok-4.7` | xAI | Reasoning model. About USD 2 / 6 per million tokens in / out: about 1 US cent per question. Global deployment. |
| Embeddings | `embed-v-4-0` | Cohere | 1,536 dimensions. Embedding the pack costs a fraction of a cent. Global deployment. |

Both are called through Azure's OpenAI-compatible v1 API with an Entra token, from Python (`llm/`) and .NET (`IChatClient`, `IEmbeddingGenerator`), with every call's tokens and latency logged (LLM-1 to LLM-7). Switching to GPT later is a `.env` change. Live calls to both are tested from both sides, and Grok handles strict JSON-schema output.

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

1. **#36 eval runner.** One command runs a chosen subset of `eval/qa.jsonl` against POST /ask (the API running locally). It scores answer correctness with an LLM judge (`llm`, checking the expected facts), the cited file and page, and the exact "Not found in this pack." It writes results to `eval/results/` with date, git commit and model config. /ask already returns what was retrieved and the token usage (ASK-7).
2. **#15 Gate 1** with that runner.

**/ask so far** (informal, 19 Gate 1 questions, Grok 4.7): all 16 answerable questions right or nearly right, all 3 unanswerable declined, every quote verified. About USD 0.18 a run; median 10 s per answer. Still a little incomplete: Q040 doesn't say Craig is still assigned to isolation work (needs a second document), and Q002 leaves out the products liability figure. Details in src/api/README.md.

Also open, any time: **#38** (human review of the pack, no Azure needed), and the user's **Billing support request for #39** (still worth sending, so the planned GPT models can be compared in #27).

## Open questions

- **Semantic ranker:** does the free Search tier accept the free plan, and does it help on top of hybrid? Free to try; it changes the live Search service, so it needs the user's go-ahead. (ING-14)
- **Bicep vs portal:** a Bicep deployment would pin the Grok and Cohere model versions (`NoAutoUpgrade`); the portal left them on auto-upgrade. Not applied yet; harmless either way.

## Where things are documented

| Topic | File |
| --- | --- |
| How the whole thing works, plus a glossary | [how-it-works.md](how-it-works.md) |
| Ingestion: parse, chunk, embed, index, search | [ingestion/README.md](../ingestion/README.md), [DECISIONS.md](../ingestion/DECISIONS.md) |
| Model client (Python and .NET) | [llm/README.md](../llm/README.md), [DECISIONS.md](../llm/DECISIONS.md) |
| Test data and scoring | [eval/README.md](../eval/README.md), [DECISIONS.md](../eval/DECISIONS.md) |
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
