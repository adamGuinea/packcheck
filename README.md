# PackCheck

**AI prequalification gap checker for mining-services suppliers.** *Work in progress.*

Suppliers to Queensland miners re-prove their compliance by hand for every principal contractor and every tender: matching the principal's prequalification requirements against a scattered pack of safety plans, SWMS, licences, insurance certificates and training records. PackCheck reads the principal's requirements, checks the supplier's document pack against them, and returns a gap matrix (Met / Partial / Missing / Expired) where every finding cites the exact document and page. It also answers questions about the pack and flags upcoming expiries.

PackCheck prepares and checks the evidence. A person still signs it off.

## Status

Being built in three two-week phases, tracked in [Issues](../../issues) and [Milestones](../../milestones):

1. **Corpus and ingestion:** synthetic supplier pack, seeded defects, test set, parsing and indexing, Q&A with citations
2. **Gap checking:** requirement extraction, gap matrix, expiry register, web app
3. **Prove and ship:** evaluation harness, model comparison, deployment, demo video

## Documentation

- [How it works](docs/how-it-works.md): the pipeline in plain English, and a glossary
- [Status and handover](docs/STATUS.md): what's done, what's blocked, what's next
- [Gate 1](docs/gate1.md): Q&A results, what failed and why
- [Gate 2](docs/gate2.md): gap checker against the planted defects, false positives, what to tune
- [Model comparison](docs/model-comparison.md): cheaper Grok models against grok-4.7 (first pass)
- Each area has a README (what it does, how to run it) and a DECISIONS file (why it's built that way): [ingestion](ingestion/README.md), [model client](llm/README.md), [requirement extraction](requirements/README.md), [expiry register](expiries/README.md), [document audit](audit/README.md), [evaluation](eval/README.md), [infrastructure](infra/README.md), [synthetic pack](tools/synthpack/README.md), [API and /ask](src/api/README.md), [web app](src/web/README.md)

## Planned architecture

- **Ingestion (Python):** Azure AI Document Intelligence → chunks with document, page and date metadata → embeddings → Azure AI Search (hybrid keyword + vector)
- **Requirement extraction (Python, for now):** a principal's document → a checklist of requirements, each with its page (REQ-1)
- **API (.NET / ASP.NET Core):** Q&A with citations, gap checking, expiry register
- **Web (React):** Q&A, gap matrix, expiries; citations open the PDF at the cited page
- **Models:** behind one interface, so models can be swapped and compared on the same test set (OpenAI, Grok, Cohere and Claude models, all through Microsoft Foundry)
- **Evaluation (Python):** versioned test set and seeded defects; every change is scored
- **Infrastructure:** Bicep, Entra ID, App Insights

## Repository layout

| Folder | Contents |
| --- | --- |
| `infra/` | Bicep templates and parameter files |
| `ingestion/` | Parsing, chunking, embedding and indexing (Python) |
| `llm/` | Model client: chat and embedding calls, usage logging (Python) |
| `requirements/` | Requirement extraction from a principal's document (Python) |
| `expiries/` | The expiry register: every expiry and due date in the pack (Python) |
| `audit/` | The document audit: problems inside the pack's documents (Python) |
| `src/api/` | .NET API (`PackCheck.slnx`: `PackCheck.Api` and `PackCheck.Api.Tests`) |
| `src/web/` | React front end |
| `eval/` | Test set, seeded defects, evaluation harness and results |
| `tests/` | Python tests |
| `data/synthetic/` | Fictional supplier document pack (committed) |
| `data/public/` | Third-party public documents, downloaded by script (not committed) |
| `docs/` | Notes, diagrams, write-ups |
| `tools/synthpack/` | Generator for the synthetic pack: document register, Markdown/YAML sources, build script |

## Running locally

### Prerequisites

| Tool | Version | Install on macOS |
| --- | --- | --- |
| .NET SDK | 11.0.100 or a later 11.0 feature band (pinned in `global.json`) | `brew install --cask dotnet-sdk` |
| Node.js | 22.22.2 or later (CI uses 24) | `brew install node` |
| uv | any recent | `brew install uv` |
| Python | 3.14 (`.python-version`) | uv installs it for you |
| Azure CLI | any recent, from ingestion (#10) onwards | `brew install azure-cli` |

### Azure resources

Bicep in `infra/` creates storage, Document Intelligence, AI Search (free tier) and an Azure AI Services (Foundry) resource with the model deployments, in `rg-packcheck-demo`. Everything uses Entra ID; keys are disabled.

```bash
az login
export PACKCHECK_DEVELOPER_OBJECT_ID=$(az ad signed-in-user show --query id -o tsv)   # your data-plane roles
az deployment group what-if -g rg-packcheck-demo --parameters infra/demo.bicepparam   # preview
az deployment group create  -g rg-packcheck-demo --parameters infra/demo.bicepparam -n packcheck-core
```

Azure currently blocks OpenAI model deployments on this subscription (error 715-123420, #39), so add `PACKCHECK_DEPLOY_OPENAI_MODELS=false` to both commands. That deploys everything else, including the Grok chat and Cohere embedding models the demo uses in the meantime.

### Settings

Copy `.env.example` to `.env` and fill in the endpoints from the deployment outputs. Nothing secret goes in it: services sign in with your `az login` session locally, and with managed identities in Azure.

### Python: tools, evaluation, ingestion

```bash
uv sync                                    # create .venv from uv.lock
uv run pytest                              # tests
uv run ruff check . && uv run ruff format --check .
uv run python tools/synthpack/check.py     # check the synthetic pack sources
uv run python tools/synthpack/build.py     # rebuild data/synthetic/ and eval/defects.csv
uv run python eval/build_qa.py             # validate the Q&A set, rebuild eval/qa.jsonl
uv run python tools/fetch_public.py        # download the public source documents into data/public/
uv run python -m ingestion.upload          # copy the pack to blob storage (needs az login and .env)
uv run python -m ingestion.parse           # parse with Document Intelligence; cached, so unchanged files aren't re-billed
uv run python -m ingestion.chunk           # split the parsed pack into chunks: data/cache/chunks.jsonl
uv run python -m ingestion.index           # embed the chunks and load them into the AI Search index
uv run python -m ingestion.search "Who holds a dogging licence?"   # eyeball the top 5 chunks (hybrid search)
uv run python eval/retrieval.py --compare  # retrieval recall@5 and hit@5: keyword, vector and hybrid
uv run python -m llm                       # check the configured chat and embedding models answer
uv run python eval/run_qa.py --gate1       # score POST /ask on the Gate 1 questions (start the API first)
uv run python -m requirements             # extract both principal documents' requirements: data/cache/requirements/
uv run python -m expiries                 # build the expiry register: data/cache/expiries/register.json
uv run python -m expiries --relink        # apply the renewal rules again to the saved register (no model calls)
uv run python eval/expiry_register.py     # check every register date is in its document, and the dated defects
uv run python -m audit                    # audit the pack's documents: data/cache/audit/findings.json (after expiries)
uv run python -m audit --refresh-expiries # redo only the expired-item findings from the register (no model calls)
uv run python eval/gate2.py               # Gate 2: gap check Queensland Hydro, score against every planted defect
```

### .NET: API

```bash
cd src/api
dotnet test                                # build and run the tests
dotnet run --project PackCheck.Api         # http://localhost:5080/health
```

In Development, the OpenAPI document is at `/openapi/v1.json`. `PackCheck.Api/PackCheck.Api.http` has requests you can send from VS Code.

### Web app

Start the API first, then:

```bash
cd src/web
npm install
npm run dev                                # http://localhost:5173 (sends /api to the API on 5080)
npm test
```

Sign-in uses two Entra app registrations whose IDs go in `.env`: see [src/web/README.md](src/web/README.md#sign-in).

### CI

GitHub Actions runs on every push to `main` and every pull request: lint, format and tests for the Python and .NET sides, tests and a build for the web app, and a check that `eval/` is up to date with its sources.

## Data

All supplier documents in this repo belong to a **fictional company** and are marked as samples. Any resemblance to a real business is unintended. Regulatory, guidance and principal-contractor documents are downloaded from their public sources rather than redistributed; see [data/public/SOURCES.md](data/public/SOURCES.md) for each one's licence.

## Licence

Code is MIT licensed (see [LICENSE](LICENSE)).
