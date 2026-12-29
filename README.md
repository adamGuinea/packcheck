# PackCheck

**AI prequalification gap checker for mining-services suppliers.** *Working locally; not deployed yet.*

Suppliers to Queensland miners prove their compliance by hand for every principal contractor and every tender, matching the principal's requirements against a scattered pack of safety plans, SWMS, licences, insurance certificates and training records. PackCheck reads the requirements, checks the supplier's pack against them, and returns a gap matrix (Met / Partial / Missing / Expired) that cites the evidence it used, down to the page, sheet or section. It also answers questions about the pack and flags upcoming expiries.

PackCheck prepares and checks the evidence. A person still signs it off.

![An answer saying the public liability insurance has expired, with the insurance certificate open beside it and the quoted lines highlighted](docs/images/document-viewer.png)

*Asking whether the insurance is current, then opening the cited page. The answer is a saved one from the Gate 1 test run below, and the certificate belongs to a fictional company.*

## What it does

- **Ask:** answers questions using only the pack, with quotes checked word for word against the source. It says so when the pack doesn't hold the answer.
- **Gap matrix:** checks every requirement in a principal's document against the pack, and exports the result to CSV or PDF.
- **Expiries:** lists every expiry and due date in the pack, with filters and a check date you can change.
- **Document viewer:** opens PDFs at the cited page with the quoted words highlighted.

## How it works

```mermaid
flowchart LR
    A[Supplier pack<br/>PDF, Word, Excel,<br/>scans, photos] -->|parse, chunk, embed| B[Azure AI Search<br/>keyword + vector]
    R[Principal's document] -->|extract| C[Requirements]
    A -->|check dates and documents| D[Expiry register<br/>and document audit]
    B --> E[.NET API]
    C --> E
    D --> E
    E <--> M[Language model]
    E --> W[React app<br/>answers, gap matrix, expiries]
```

| Part | Built with |
| --- | --- |
| Ingestion, requirement extraction, audit and evaluation | Python, Azure AI Document Intelligence, Azure AI Search |
| API | .NET, ASP.NET Core |
| Web app | React, TypeScript |
| Models | Grok for chat and Cohere for embeddings, through Microsoft Foundry. They sit behind one interface, so they can be swapped and compared |
| Infrastructure and sign-in | Bicep, Entra ID |

[How it works](docs/how-it-works.md) explains the pipeline in plain English, with a glossary.

## Results

Changes are scored against a fixed test set: 79 questions, and a pack with 15 planted defects.

| Test | Official saved run | Since then |
| --- | --- | --- |
| [Gate 1](docs/gate1.md): 20 questions, answered correctly with the right citation | 19 of 20 | 19 of 20 |
| [Gate 2](docs/gate2.md): planted defects found by a full gap check | 15 of 15, no false alarms on the 4 decoys | 14 of 15 in each of two reruns. The first miss led to a fix. In the second, the model service was overloaded and 19 of 52 requirements failed. A clean rerun is still to come |

On all 79 questions, the latest run passed 69. Scores move by about 2 between runs, because the models don't give the same answer every time.

Three cheaper Grok models passed 44 to 53 of the 79, against 68 for the one in use, so the dearer one stayed. See the [model comparison](docs/model-comparison.md).

## Status

| Phase | State |
| --- | --- |
| 1. Reading and searching the pack, Q&A with citations | Done, apart from OpenAI models, which Azure blocks on this subscription ([#39](../../issues/39)) |
| 2. Gap checking, expiry register, web app | Built. A clean Gate 2 rerun ([#43](../../issues/43)) and a safety professional's review of the pack ([#38](../../issues/38)) are left |
| 3. Fuller evaluation, deployment, demo video | Next |

Work is tracked in [Issues](../../issues) and [Milestones](../../milestones), and [Status and handover](docs/STATUS.md) has the detail.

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

Each area has a README (what it does, how to run it) and a DECISIONS file (why it's built that way): [ingestion](ingestion/README.md), [model client](llm/README.md), [requirement extraction](requirements/README.md), [expiry register](expiries/README.md), [document audit](audit/README.md), [evaluation](eval/README.md), [infrastructure](infra/README.md), [synthetic pack](tools/synthpack/README.md), [API and /ask](src/api/README.md), [web app](src/web/README.md)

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
