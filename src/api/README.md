# API

The .NET (ASP.NET Core minimal API) back end the web app will call. **Today it only has a health check.** Each endpoint arrives with its issue.

```bash
cd src/api
dotnet test                          # build and run the tests
dotnet run --project PackCheck.Api   # http://localhost:5080/health
```

In Development, the OpenAPI document is at `/openapi/v1.json`. `PackCheck.Api/PackCheck.Api.http` has requests you can send from VS Code.

## Planned endpoints

| Endpoint | Issue | What it does |
| --- | --- | --- |
| `GET /health` | #35 | Liveness check. **Done.** |
| `POST /ask` | #14 | Search the index, ask the model, return the answer with citations (file, page or section, quote), or "Not found in this pack." |
| requirement extraction | #16 | Turn a principal's prequalification document into a list of requirements. |
| gap check | #18 | Met / Partial / Missing / Expired for each requirement, with evidence. |
| expiry register | #19 | Everything in the pack with an expiry date, as of the check date. |

Model calls go through one interface (`IChatModel`, `IEmbeddingModel`, #13), so the model is chosen by configuration, not code.

## Layout

| Path | Contents |
| --- | --- |
| `PackCheck.slnx` | Solution (the new XML format) |
| `Directory.Build.props` | Settings shared by both projects: nullable on, warnings are errors, recommended analysers |
| `PackCheck.Api/` | The app (`Program.cs`) |
| `PackCheck.Api.Tests/` | xUnit tests that start the app in memory with `WebApplicationFactory` |

The .NET SDK version is pinned in the repo's `global.json` (11.0.100, later feature bands allowed).

## Decisions

- **API-1 .NET for the API, Python for ingestion and evaluation (project plan).** Python has the best tooling for document parsing and evaluation. ASP.NET Core is a strong, typed choice for the service real users hit, and it shows both stacks.
- **API-2 Minimal API, no controllers.** A handful of endpoints doesn't need the ceremony. Revisit if it grows past a dozen.
- **API-3 No HTTPS redirection in the app.** In Azure, TLS ends at the platform's ingress (#30), so the app itself only ever sees plain HTTP.
- **API-4 Tests start the real app in memory.** `public partial class Program` lets `WebApplicationFactory` host it. Endpoint tests then go through real routing and middleware without a network.
- **API-5 Same search, same settings as Python.** /ask will query the same AI Search index with the same fields and filters as `ingestion/search.py`. Retrieval scores measured in Python then hold for the API.
