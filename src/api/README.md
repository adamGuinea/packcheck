# API

The .NET (ASP.NET Core minimal API) back end the web app will call. **Today it has a health check, the model client (#13) and POST /ask (#14).** Each endpoint arrives with its issue.

```bash
cd src/api
dotnet test                          # build and run the tests
dotnet run --project PackCheck.Api   # http://localhost:5080/health
```

In Development, the OpenAPI document is at `/openapi/v1.json`. `PackCheck.Api/PackCheck.Api.http` has requests you can send from VS Code.

In Development the API reads the repo's `.env` (values already set in the environment win), so it uses the same settings as the Python side. Run the tests that call the real models (about a cent) with:

```bash
PACKCHECK_LIVE_MODELS=1 dotnet test --filter "FullyQualifiedName~LiveModelTests"
```

## Planned endpoints

| Endpoint | Issue | What it does |
| --- | --- | --- |
| `GET /health` | #35 | Liveness check. **Done.** |
| `POST /ask` | #14 | Search the index, ask the model, return the answer with citations (file, page or section, quote), or "Not found in this pack." **Done.** |
| requirement extraction | #16 | Not an endpoint for now: a Python step in [requirements/](../../requirements/README.md) writes the list, and the gap checker reads it (REQ-1). |
| gap check | #18 | Met / Partial / Missing / Expired for each requirement, with evidence. |
| expiry register | #19 | Everything in the pack with an expiry date, as of the check date. |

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

Both call Azure's OpenAI-compatible v1 endpoint with an Entra token, and are wrapped so every call logs its deployment, tokens (reasoning counted as output) and latency. Nothing connects until a model is first used, so the app starts without model settings. A missing setting fails then, naming the setting. Code in `PackCheck.Api/Models/`; reasoning in [llm/DECISIONS.md](../../llm/DECISIONS.md) (shared with the Python client in `llm/`).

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
