# PackCheck

**AI prequalification gap checker for mining-services suppliers.** *Work in progress.*

Suppliers to Queensland miners re-prove their compliance by hand for every principal contractor and every tender: matching the principal's prequalification requirements against a scattered pack of safety plans, SWMS, licences, insurance certificates and training records. PackCheck reads the principal's requirements, checks the supplier's document pack against them, and returns a gap matrix (Met / Partial / Missing / Expired) where every finding cites the exact document and page. It also answers questions about the pack and flags upcoming expiries.

PackCheck prepares and checks the evidence. A person still signs it off.

## Status

Being built in three two-week phases, tracked in [Issues](../../issues) and [Milestones](../../milestones):

1. **Corpus and ingestion:** synthetic supplier pack, seeded defects, test set, parsing and indexing, Q&A with citations
2. **Gap checking:** requirement extraction, gap matrix, expiry register, web app
3. **Prove and ship:** evaluation harness, model comparison, deployment, demo video

## Planned architecture

- **Ingestion (Python):** Azure AI Document Intelligence → chunks with document, page and date metadata → Azure AI Search (hybrid keyword + vector)
- **API (.NET / ASP.NET Core):** Q&A with citations, requirement extraction, gap checking, expiry register
- **Web (React):** Q&A, gap matrix, expiries; citations open the PDF at the cited page
- **Models:** behind one interface, so models can be swapped and compared on the same test set (Azure OpenAI, Claude via Microsoft Foundry)
- **Evaluation (Python):** versioned test set and seeded defects; every change is scored
- **Infrastructure:** Bicep, Entra ID, App Insights

## Repository layout

| Folder | Contents |
| --- | --- |
| `infra/` | Bicep templates and parameter files |
| `ingestion/` | Parsing, chunking and indexing (Python) |
| `src/api/` | .NET API |
| `src/web/` | React front end |
| `eval/` | Test set, seeded defects, evaluation harness and results |
| `data/synthetic/` | Fictional supplier document pack (committed) |
| `data/public/` | Third-party public documents, downloaded by script (not committed) |
| `docs/` | Notes, diagrams, write-ups |
| `tools/synthpack/` | Generator for the synthetic pack: document register, Markdown/YAML sources, build script |

## Data

All supplier documents in this repo belong to a **fictional company** and are marked as samples. Any resemblance to a real business is unintended. Regulatory and guidance documents are downloaded from their public sources rather than redistributed; see `data/public/` once the download script exists.

## Licence

Code is MIT licensed (see [LICENSE](LICENSE)).
