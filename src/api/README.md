# API

The .NET (ASP.NET Core minimal API) back end the web app will call. **Today it has a health check, the model client (#13), POST /ask (#14), POST /gaps (#18) and GET /expiries (#19).** Each endpoint arrives with its issue.

```bash
cd src/api
dotnet test                          # build and run the tests
dotnet run --project PackCheck.Api   # http://localhost:5080/health
```

In Development, the OpenAPI document is at `/openapi/v1.json`. `PackCheck.Api/PackCheck.Api.http` has requests you can send from VS Code.

In Development the API reads the repo's `.env` (values already set in the environment win), so it uses the same settings as the Python side.

**Sign-in.** With `ENTRA_TENANT_ID` and `ENTRA_API_CLIENT_ID` set, every endpoint except `/health` needs an Entra ID bearer token with the `access_as_user` scope (AUTH-1). Without them, the API is open, in Development only (AUTH-2). To call it from a terminal, get a token through the Azure CLI (AUTH-3):

```bash
TOKEN=$(az account get-access-token --scope "api://$ENTRA_API_CLIENT_ID/access_as_user" --query accessToken -o tsv)
```

```bash
curl -s localhost:5080/expiries -H "Authorization: Bearer $TOKEN"
```

The eval scripts (`eval/run_qa.py`, `eval/gate2.py`) do this themselves. Run the tests that call the real models (about a cent) with:

```bash
PACKCHECK_LIVE_MODELS=1 dotnet test --filter "FullyQualifiedName~LiveModelTests"
```

## Planned endpoints

| Endpoint | Issue | What it does |
| --- | --- | --- |
| `GET /health` | #35 | Liveness check. **Done.** |
| `POST /ask` | #14 | Search the index, ask the model, return the answer with citations (file, page or section, quote), or "Not found in this pack." **Done.** |
| requirement extraction | #16 | Not an endpoint for now: a Python step in [requirements/](../../requirements/README.md) writes the list, and the gap checker reads it (REQ-1). |
| `GET /principals`, `GET /gaps/reports/{document}`, `POST /gaps/runs`, `GET /gaps/runs/{id}` | #23 | The extracted principals with their latest check; the latest saved report; a check run in the background, and its progress (GAP-11, GAP-12). **Done.** |
| `GET /gaps/reports/{document}/export.csv`, `.../export.pdf` | #24 | The latest saved gap matrix as a CSV file or a branded PDF report (PDF-1 to PDF-3). **Done.** |
| `POST /gaps` | #18 | Met / Partial / Missing / Expired for each of a principal document's requirements, with whether it applies, a reason and citations. **Done.** |
| `GET /documents`, `GET /documents/{name}` | #22 | The pack's document names, and one document's file (for the viewer). Only names in the pack are served (DOC-2). **Done.** |
| `GET /expiries` | #19 | Every expiry and due date in the pack, expired / expiring / current at the check date, with its source and quote. **Done.** |

## POST /ask (#14)

```bash
curl -s localhost:5080/ask -H 'Content-Type: application/json' -d '{"question": "Is our public liability insurance current?"}'
```

An example response, trimmed:

```json
{
  "question": "Is our public liability insurance current?",
  "found": true,
  "answer": "No. Policy SAMPLE-PL-2026-00417 covers 4:00 pm 18/01/2026 to 4:00 pm 18/01/2027, so it is expired at the check date of 1 February 2027.",
  "citations": [
    { "file": "COC Public Liability 26-27.pdf", "documentNumber": "SAMPLE-PL-2026-00417", "page": 1, "section": "…",
      "quote": "4:00 pm 18/01/2026 to 4:00 pm 18/01/2027", "quoteVerified": true, "superseded": false, … }
  ],
  "retrieved": [ { "number": 1, "file": "COC Public Liability 26-27.pdf", "page": 1, "score": 0.03, … }, … ],
  "usage": { "model": "grok-4.7", "inputTokens": 3024, "outputTokens": 716, "reasoningTokens": 574, "searchMs": 1578, "modelMs": 9544 },
  "checkDate": "2027-02-01"
}
```

How it works:

1. **Search:** hybrid search on the index for the top 8 passages, the same query as `ingestion/search.py`. The question is embedded with the same model as the chunks.
2. **Prompt:** the passages are numbered, each with a header line (file, document number and revision, page, sheet or section, and SUPERSEDED for an old revision). The instructions say: answer only from them, cite passage numbers with exact quotes, judge dates against the check date (`PACKCHECK_CHECK_DATE`), and say "Not found in this pack." when they don't answer it.
3. **Answer:** the chat model replies in a strict JSON schema (`found`, `answer`, `citations: [{passage, quote}]`).
4. **Check:** citations are mapped back to file, page and section, and each quote is checked word for word against its passage (`quoteVerified`). Bad passage numbers are dropped. If no passages come back, the model isn't called.

**Citations:** `page` is set for PDFs and images. A Word file is cited by `section`, because Document Intelligence treats it as one page. Excel is cited by `sheet`.

**Errors:** an empty or overlong question (over 1,000 characters) gets 400. A model reply that isn't the JSON asked for gets 502.

**First try on the 20 Gate 1 questions** (2026-11-25, Grok 4.7, informal; #36 does the scoring):

- All 17 answerable questions were answered correctly or nearly, and all 3 unanswerable ones were declined.
- No unverified quotes.
- About USD 0.18 for the run. Median 10 s per answer, max 20 s, mostly Grok's thinking time.

## Models (#13)

Endpoints get models by dependency injection, through Microsoft.Extensions.AI's standard interfaces:

- `IChatClient`: the chat model, `AZURE_OPENAI_CHAT_DEPLOYMENT` (`grok-4.7` today)
- `IEmbeddingGenerator<string, Embedding<float>>`: the embedding model, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` (`embed-v-4-0`)

Both call Azure's OpenAI-compatible v1 endpoint with an Entra token, and are wrapped so every call logs its deployment, tokens (reasoning counted as output) and latency. Nothing connects until a model is first used, so the app starts without model settings. A missing setting fails then, naming the setting. Empty replies from Azure are retried after 10, 30 and 60 seconds, and each try may take 5 minutes (LLM-9). Code in `PackCheck.Api/Models/`; reasoning in [llm/DECISIONS.md](../../llm/DECISIONS.md) (shared with the Python client in `llm/`).

## Layout

| Path | Contents |
| --- | --- |
| `PackCheck.slnx` | Solution (the new XML format) |
| `Directory.Build.props` | Settings shared by both projects: nullable on, warnings are errors, recommended analysers |
| `PackCheck.Api/` | The app (`Program.cs`), `DotEnv.cs` (loads `.env` in Development) |
| `PackCheck.Api/Models/` | Model settings, registration and usage logging (#13) |
| `PackCheck.Api/Ask/` | POST /ask (#14): hybrid search (`PackSearch.cs`), the prompt and answer schema (`AskPrompt.cs`), citation mapping and quote checks (`AskService.cs`), the endpoint (`AskEndpoints.cs`) |
| `PackCheck.Api.Tests/` | xUnit tests: the app in memory with `WebApplicationFactory`, model options and logging with fakes, and opt-in live model tests |

The .NET SDK version is pinned in the repo's `global.json` (11.0.100, later feature bands allowed).

## Decisions

Why the API is built this way: [DECISIONS.md](DECISIONS.md) (API-1 to API-7, and ASK-1 to ASK-8 for /ask). Model client choices are LLM-1 to LLM-7 in [llm/DECISIONS.md](../../llm/DECISIONS.md).

## POST /gaps (#18)

Checks the pack against one principal document's extracted requirements and returns the gap matrix: a finding for each requirement.

```bash
curl -s localhost:5080/gaps -H 'Content-Type: application/json' -d '{"document": "qh-hs-gui-001"}'
curl -s localhost:5080/gaps -H 'Content-Type: application/json' -d '{"document": "qh-hs-gui-001", "ids": ["QH-001", "QH-002"]}'
```

`document` is a principal document's id from `data/public/sources.yaml`, and its requirements must have been extracted first (`uv run python -m requirements`, REQ-1). `ids` checks just those requirements. A whole document takes minutes: about 8 for Queensland Hydro's 52 requirements, at about USD 1.

An example finding, trimmed:

```json
{
  "id": "QH-002",
  "requirement": "Supply Workcover workers compensation insurance certificates of currency.",
  "category": "Insurance – workers' compensation",
  "condition": "",
  "principalPage": 1,
  "status": "Partial",
  "applies": "yes",
  "reason": "The WorkCover certificate of currency is in the name of Isaac Valley Hydraulic Services Pty Ltd, not Isaac Valley Hydraulics Pty Ltd.",
  "citations": [ { "file": "WorkCover COC.pdf", "page": 1, "quote": "…", "quoteVerified": true, … } ],
  "retrieved": [ … ],
  "usage": { "model": "grok-4.7", "inputTokens": 2900, "outputTokens": 2100, … }
}
```

The report also has the document's title and publisher, the extraction model and prompt version, the supplier, the check date, and a summary: counts by status and by `applies`, unverified quotes, tokens and time.

How it works, for each requirement:

1. **Search:** the requirement's text plus the evidence it expects, hybrid search, top 10 passages after dropping superseded revisions (GAP-2, GAP-7).
2. **Finding:** the chat model reads the requirement, its condition, the expected evidence and the numbered passages, and replies in a strict schema: `applies` (yes / no / unclear), `status` (Met / Partial / Missing / Expired), `reason` and `citations` (GAP-3, GAP-4).
3. **Check:** citations are mapped to file and page and quotes verified, the same as /ask.

**Known problems in the pack** (GAP-9): if the document audit has been built (`uv run python -m audit`), every requirement's prompt also lists the problems it found, including expired items from the expiry register. The model takes those that bear on the requirement into account and lists their ids in `packFindings`. The report's `packFindings` list gives each problem with the requirements that used it. One no requirement used is marked `outsideRequirements`: a problem the principal's document doesn't ask about, which a reviewer should still see.

Each requirement gets one search for its text and evidence, and one for each kind of evidence it expects (GAP-10).

Requirements run four at a time (`PACKCHECK_GAP_CONCURRENCY`). One that fails (a rate limit, an unusable reply) comes back as `Error` with the message, and the rest still run (GAP-6).

| Setting | Default | Meaning |
| --- | --- | --- |
| `PACKCHECK_SUPPLIER` | `Isaac Valley Hydraulics Pty Ltd` (appsettings.json) | The legal name the evidence should be in |
| `PACKCHECK_REQUIREMENTS_DIR` | the repo's `data/cache/requirements` | Where the extracted requirements are |
| `PACKCHECK_GAP_CONCURRENCY` | `4` | Requirements checked at once |
| `PACKCHECK_AUDIT_FINDINGS` | the repo's `data/cache/audit/findings.json` | The document audit's findings, if built |
| `PACKCHECK_CHECK_DATE` | today | The "as of" date, shared with /ask |

Errors: 400 when `document` is empty, 404 when it hasn't been extracted or an id isn't one of its requirements.

**First results** (2026-11-27, grok-4.7, check date 1 February 2027; the reports are in `data/cache/gaps/`, not committed):

| Document | Met | Partial | Missing | Expired | Applies unclear | Time | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Queensland Hydro (52) | 14 | 17 | 20 | 1 | 9 | 8 min | about USD 1 |
| MinRes isolation (91) | 5 | 46 | 40 | 0 | 24 | 19 min | about USD 2.40 |

**Planted defects the reasons clearly name:**
- **Queensland Hydro:** D01 (public liability expired), D02 (WorkCover in another company's name), D13 (HSE policy unsigned)
- **MinRes:** D06 (an isolation competency expired while the worker is still assigned) and D07 (the SWMS's crew lock contradicts the isolation procedure). D07 shows up in about ten findings.

Scoring every defect, and listing the false positives, is Gate 2 (#25).

**Many of the Missing findings are real gaps in the pack, not mistakes.**
- **Queensland Hydro:** the pack was never built to answer its questionnaire. It has no past-performance statement and no permit to work procedure, and the system is aligned to ISO 45001 but not certified.
- **MinRes:** most of its 91 items are MinRes's own process (its assessments, its permit boards). Against a supplier's own pack, those mostly reduce to one action: commit to following MinRes's procedure on its sites.

## GET /expiries (#19)

The expiry register: every expiry and due date in the pack, built offline by `uv run python -m expiries` (EXP-1), with each item's status worked out here against the check date.

```bash
curl -s localhost:5080/expiries
curl -s 'localhost:5080/expiries?status=expired'
curl -s 'localhost:5080/expiries?days=30'
curl -s 'localhost:5080/expiries?checkDate=2027-06-01'
```

`checkDate` (yyyy-MM-dd, 2000 to 2100) works the statuses out as at another date, without rebuilding the register (EXP-6). It defaults to the configured check date. `days` is the "expiring" window (0 to 365, default 60). `status` filters to expired, expiring or current. The summary always counts the whole register. Items are soonest first, each with `what`, `holder`, `kind`, the printed `date`, the `due` date, `derived` (a worked-out SDS review date), `status`, `daysLeft` (from the check date to the due date; negative once it has passed), `replacedBy`, the `quote` and `column` it comes from, and its `sources`. Field meanings: [expiries/README.md](../../expiries/README.md).

| Setting | Default | Meaning |
| --- | --- | --- |
| `PACKCHECK_EXPIRY_REGISTER` | the repo's `data/cache/expiries/register.json` | The built register |
| `PACKCHECK_CHECK_DATE` | today | The "as of" date, shared with /ask and /gaps |

Errors: 400 for a bad `days` or `status`, 404 when the register hasn't been built.
