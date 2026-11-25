# API

The .NET (ASP.NET Core minimal API) back end the web app will call. **Today it has a health check and the model client (#13).** Each endpoint arrives with its issue.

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
| `POST /ask` | #14 | Search the index, ask the model, return the answer with citations (file, page or section, quote), or "Not found in this pack." |
| requirement extraction | #16 | Turn a principal's prequalification document into a list of requirements. |
| gap check | #18 | Met / Partial / Missing / Expired for each requirement, with evidence. |
| expiry register | #19 | Everything in the pack with an expiry date, as of the check date. |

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
| `PackCheck.Api.Tests/` | xUnit tests: the app in memory with `WebApplicationFactory`, model options and logging with fakes, and opt-in live model tests |

The .NET SDK version is pinned in the repo's `global.json` (11.0.100, later feature bands allowed).

## Decisions

- **API-1 .NET for the API, Python for ingestion and evaluation (project plan).** Python has the best tooling for document parsing and evaluation. ASP.NET Core is a strong, typed choice for the service real users hit, and it shows both stacks.
- **API-2 Minimal API, no controllers.** A handful of endpoints doesn't need the ceremony. Revisit if it grows past a dozen.
- **API-3 No HTTPS redirection in the app.** In Azure, TLS ends at the platform's ingress (#30), so the app itself only ever sees plain HTTP.
- **API-4 Tests start the real app in memory.** `public partial class Program` lets `WebApplicationFactory` host it. Endpoint tests then go through real routing and middleware without a network.
- **API-5 Same search, same settings as Python.** /ask will query the same AI Search index with the same fields and filters as `ingestion/search.py`. Retrieval scores measured in Python then hold for the API.
- **API-6 Models are registered lazily.** Model clients are created the first time an endpoint asks for one. /health and the tests don't need Azure, and a missing setting gives a clear error at the point of use instead of stopping the app.
- **API-7 `.env` in Development only.** Shared settings with Python locally (LLM-2). In Azure, settings come from the app's configuration, and no file is read.
- Model choices (Microsoft.Extensions.AI, token counting, live tests): LLM-1 to LLM-7 in [llm/DECISIONS.md](../../llm/DECISIONS.md).
