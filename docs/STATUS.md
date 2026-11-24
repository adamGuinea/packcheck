# Status and handover

Where PackCheck is up to, what's blocked, and what comes next. **Read this first when picking the project up.** Update it whenever an issue closes or something gets blocked or unblocked.

Last updated: 2026-11-24, partway through #12.

## Where we are

Phase 1 (corpus and ingestion) of three. Issues and milestones are on GitHub; each issue has a checklist.

| Issue | What | State |
| --- | --- | --- |
| #1–#9, #35 | Repo, Azure subscription, Bicep, public docs, fictional supplier, synthetic pack, defects, messiness, Q&A set, CI | Done |
| #10 | Upload and parse with Document Intelligence | Done |
| #11 | Chunking with metadata | Done |
| **#12** | **Search index** | **Keyword half done; vector half blocked by #39** |
| #39 | Azure blocks model deployments (error 715-123420) | **Blocked, waiting on Microsoft** |
| #13 | Swappable model client | Not started; real calls need #39 |
| #14 | POST /ask with citations | Not started; needs #13 |
| #36 | Minimal eval runner (answers) | Not started; needs #14 |
| #15 | Gate 1: 20 questions, right page | Needs #14 and #36 |
| #16–#25, #37, #38 | Phase 2: requirements, gap checker, expiries, React app | Not started |
| #26–#34 | Phase 3: full eval harness, model comparison, deploy, demo | Not started |

## Retrieval scores so far (#12)

`uv run python eval/retrieval.py`, 69 answerable questions, top 5 results, keyword (BM25) search only.

| Search | recall@5 | hit@5 |
| --- | --- | --- |
| Plain BM25 (the default) | 0.74 | 0.83 |
| Current revisions only (`--current`) | 0.77 | 0.86 |
| With a title/section/number boost (dropped) | 0.66 | 0.74 |

By category (plain BM25): cross_doc 0.61 / 0.82, date 0.84 / 0.91, lookup 0.76 / 0.79, people 0.71 / 0.85.

What it misses, and the likely fix:

- **Different wording.** "Forklift" against a matrix that says "LF" (Q039), "employ" (Q032), "mobile number" (Q033). Fix: vector search.
- **Long table chunks.** These rank below short chunks that mention the same name (Q040). Fix: vectors, or smaller table chunks (#28).
- **The superseded SMP outranking Rev B** (Q034, Q058, Q060). Fix: prefer current revisions in /ask (a decision for #14; ING-9).

## What's blocked and why

**#39: Azure refuses OpenAI model deployments** on this subscription (error 715-123420, an account risk flag). No chat or embedding model can be deployed, so:

- #12 can't add vectors (needs an embedding model)
- #13, #14, #36 and #15 can't make real model calls

What's been tried, with tracking IDs, is on #39. Next step is the user's: send the Billing / Subscription management support request. **Don't try to get around the check** (new subscriptions, other clients and so on).

If it unblocks, do this straight away, since the block has come and gone before:

1. Create all three deployments under the Bicep names: `chat-gpt-41-mini`, `chat-gpt-5-mini`, `embed-3-small`. Bicep, or the portal with identical settings (infra/README.md).
2. Fill `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` and `AZURE_OPENAI_API_VERSION` in `.env`.
3. Check a keyless call works, run the Bicep what-if with models on, and close #39.

## What can be done while blocked

- **#12, ready for vectors:** nothing more without an embedding model.
- **#13:** the model interfaces and config, with a fake client for tests. Real Azure calls slot in later.
- **#14:** the retrieval half of /ask in .NET (query the index, build the prompt, the citation JSON schema), tested with a fake model.
- **#36:** the eval runner's structure and result files, against a stubbed /ask.
- **#38:** the human review of the synthetic pack. No Azure needed.
- **Semantic ranker:** test whether the free Search tier accepts the free semantic plan (ING-14). It's free to try; needs the user's go-ahead because it changes the live service.

## Open questions

- **/ask and superseded revisions (#14):** search current revisions first, or let the model see both? (ING-9)
- **Semantic ranker:** does the free tier allow it, and does it help once hybrid search works? (ING-14)
- **Bicep comments** in `infra/main.bicep` and `infra/demo.bicepparam` say the free tier can't use the semantic ranker. Microsoft's docs now say it can. Fix the comments once tested.

## Where things are documented

| Topic | File |
| --- | --- |
| How the whole thing works, plus a glossary | [how-it-works.md](how-it-works.md) |
| Ingestion: parse, chunk, index, search | [ingestion/README.md](../ingestion/README.md), [DECISIONS.md](../ingestion/DECISIONS.md) |
| Test data and scoring | [eval/README.md](../eval/README.md), [DECISIONS.md](../eval/DECISIONS.md) |
| Azure resources | [infra/README.md](../infra/README.md), [DECISIONS.md](../infra/DECISIONS.md) |
| The synthetic pack | [tools/synthpack/README.md](../tools/synthpack/README.md), [DECISIONS.md](../tools/synthpack/DECISIONS.md) |
| The fictional supplier's people and numbers | [supplier-profile.md](supplier-profile.md) |
| The .NET API | [src/api/README.md](../src/api/README.md) |
| Setup and every command | [README.md](../README.md) |

## Working on it

- **Issue by issue.** "Start #N" means work on that issue. "Commit and close #N" means commit straight to `main` (no branches or PRs), push, tick the issue's checklist, comment with results and close it. Only commit when asked.
- **When closing an issue,** update this file, and add a decision entry to the relevant `DECISIONS.md` for any choice a future reader would ask "why?" about.
- `uv` may not be on the PATH in agent shells. Use `.venv/bin/uv`.
- Before committing: `uv run ruff check . && uv run ruff format --check . && uv run pytest`, and `dotnet test` in `src/api` if .NET changed.
- `data/cache/` (parse results, chunks) is gitignored. A fresh clone has to parse again: about AUD 0.65, and it needs `az login` and `.env`.
