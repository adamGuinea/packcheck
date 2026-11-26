# API decisions

Why the .NET API is built the way it is. Add a new entry rather than rewriting an old one; mark reversed ones **Replaced by …**. Model client choices are in [llm/DECISIONS.md](../../llm/DECISIONS.md).

## API-1 .NET for the API, Python for ingestion and evaluation (project plan)

Python has the best tooling for document parsing and evaluation. ASP.NET Core is a strong, typed choice for the service real users hit, and it shows both stacks.

## API-2 Minimal API, no controllers

A handful of endpoints doesn't need the ceremony. Revisit if it grows past a dozen.

## API-3 No HTTPS redirection in the app

In Azure, TLS ends at the platform's ingress (#30), so the app itself only ever sees plain HTTP.

## API-4 Tests start the real app in memory

`public partial class Program` lets `WebApplicationFactory` host it. Endpoint tests then go through real routing and middleware without a network, with search and the model swapped for fakes.

## API-5 Same search, same settings as Python

/ask runs the same hybrid query on the same index as `ingestion/search.py` (ING-18): BM25 plus the question's vector, 50 candidates a side, reciprocal rank fusion. Retrieval scores measured in Python then hold for the API.

## API-6 Models and search are registered lazily

Clients are created the first time an endpoint asks for one. /health and the tests don't need Azure, and a missing setting gives a clear error at the point of use instead of stopping the app.

## API-7 `.env` in Development only

Shared settings with Python locally (LLM-2). It isn't standard .NET practice (`appsettings.Development.json` is), but one file means the API can't quietly embed questions with a different model than the one that embedded the chunks: same vector size, wrong model, rubbish results. Values already set in the environment win. In Azure, settings come from the app's configuration, and no file is read.

## ASK-1 Search all revisions, and mark superseded passages (#14)

**Decision.** /ask searches every revision. Passages from a superseded revision are marked SUPERSEDED in the prompt, and the model is told to answer from the current revision unless the question asks about the older one. This settles ING-9.

**Why.** Filtering to current revisions never improved retrieval, at any depth (recall@k, hybrid, all 69 answerable questions):

| k | All revisions | Current only |
| --- | --- | --- |
| 5 | 0.90 | 0.87 |
| 8 | 0.94 | 0.94 |
| 10 | 0.96 | 0.96 |

It would also make questions about the old plan unanswerable (Q069), and a gap checker needs to see an old revision to report "you sent us a superseded plan". Marking it lets the model weigh it instead.

## ASK-2 The model reads 8 passages, not 5 (#14)

**Decision.** `AskOptions.DefaultPassages = 8`.

**Why.** Recall goes from 0.90 at 5 to 0.94 at 8 and 0.96 at 10. On the Gate 1 questions, 0.89 to 0.95, with every question getting at least some evidence. Eight passages is about 1,500 more input tokens than five, a fraction of a cent. Ten adds less, and every extra passage is something else that could distract the model.

**Revisit in** #28, once #36 scores answers: try 10, and check that more passages don't hurt answer quality.

## ASK-3 The model cites passage numbers and exact quotes; the server does the rest (#14)

**Decision.** The schema asks only for `{passage, quote}` per citation. The server maps the number to file, document number, revision, page, sheet and section, and checks the quote word for word (ignoring whitespace, case and dash style) against that passage. A quote that doesn't match is kept but marked `quoteVerified: false`.

**Why.** A model copying file names and page numbers can get them wrong. A passage number can't be invented, because it's checked against the list. Quote checking catches paraphrases and made-up evidence, which is the failure that matters most in a compliance tool. Keeping unverified quotes, flagged, lets the evaluation count them instead of hiding them. First Gate 1 run: no unverified quotes.

## ASK-4 "Not found in this pack." is decided by the model, stated by the server (#14)

**Decision.** The schema has `found`. When it's false, the server replaces the answer with exactly "Not found in this pack." and drops any citations. If search returns nothing, the model isn't called at all.

**Why.** The evaluation and the UI can rely on one exact phrase and a boolean. A model saying "I couldn't find that" in its own words would be hard to score. First Gate 1 run: all 3 unanswerable questions declined.

## ASK-5 Cite pages for PDFs and images, sections for Word, sheets for Excel (#14)

**Decision.** `page` is null for `.docx` and `.xlsx` citations. Those are cited by `section` and `sheet`.

**Why.** Document Intelligence returns a Word file as one page, so "page 1" would be true but useless. The section heading is what a reader would search for (eval/README.md). Excel's "page" is just the sheet's position.

## ASK-6 Check date in the prompt; "concise but complete" (#14)

**Decision.** The system prompt gives the check date (`PACKCHECK_CHECK_DATE`) and says to state whether each date that matters is current, expired or overdue at that date. Answers should include every fact the question needs, usually in one to four sentences.

**Why.** "Expired" depends on the day you ask (EV-2), and a model's own idea of "today" is wrong. The first prompt said "be brief: one to three sentences". On the Gate 1 run it gave a calibration due date without saying it was overdue (Q052), and named two open incidents without owners or due dates (Q062). With "concise but complete" and the date-status rule, both came back complete. Answers are a little wordier, which #36's scoring will weigh.

## ASK-7 The response includes what was retrieved and what it cost (#14, #36)

**Decision.** Alongside the answer and citations, /ask returns the retrieved passages (file, page, section, score) and usage (model, input, output and reasoning tokens, search and model time).

**Why.** The evaluation runner (#36) can then tell retrieval misses from answer mistakes, and report cost and speed per model (#27) from the same call. The UI can ignore them.

## ASK-8 400 for a bad question, 502 for an unusable model reply (#14)

**Decision.** An empty question, or one over 1,000 characters, is a 400 validation problem. A reply that isn't the JSON asked for is a 502 problem, not a made-up answer.

**Why.** A caller can tell its own mistake from the model's. With a strict schema, a 502 should be rare, and when it happens it should be visible.

## ASK-9 Prompt rules for complete answers, checked on questions they weren't tuned on (#15)

**Decision.** Four general rules were added to the system prompt:
- give a rule with its conditions (scope, timing, extra requirements, exceptions)
- give every value a passage lists for what's asked
- give each register entry with its details
- when something is expired or missing, say whether a renewal appears and whether it's still assigned

A rule against adding "extra details" was tried and dropped.

**Why.** Every Gate 1 failure after #14 was a correct answer missing a fact (docs/gate1.md). With the rules, Gate 1 went from 13 to 20 of 20, and the other 59 questions from 46 to 48. Those 59 are the honest check, because the rules were written while looking at Gate 1 failures (EV-15). The "extra details" rule made those 59 worse (44), by cutting a document date one question needed, so it went.

**Cost.** Answers are longer and Grok thinks a little more: about 25% more output tokens on the full set (86,559 against 69,713), and the median answer takes 10.7 s against 8.4 s.
