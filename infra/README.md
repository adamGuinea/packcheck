# Infrastructure

The Azure resources PackCheck runs on, written in Bicep. Why it's set up this way: [DECISIONS.md](DECISIONS.md).

## What gets created

All of it in the resource group `rg-packcheck-demo` (Australia East), with names ending in a suffix unique to the resource group (`xo773edci2tts` for the demo).

| Resource | Demo name | Tier | Used for | Module |
| --- | --- | --- | --- | --- |
| Storage account + `pack` container | `stpackcheck…` | Standard LRS | The supplier pack files (#10) | `modules/storage.bicep` |
| Document Intelligence | `di-packcheck-…` | S0, pay per page | Parsing and OCR (#10) | `modules/document-intelligence.bicep` |
| AI Search | `srch-packcheck-…` | free, semantic ranker off | The chunk index (#12) | `modules/search.bicep` |
| AI Services (Foundry) + project | `ai-packcheck-…` | S0, pay per token | Chat and embedding model deployments (#13) | `modules/ai-services.bicep` |

Model deployments defined in `demo.bicepparam`. The code calls a deployment by the name set in `.env`. Azure blocks the three OpenAI ones on this subscription (#39), so the demo runs on Grok and Cohere for now.

| Deployment | Model | Provider | Kind | Purpose | Exists |
| --- | --- | --- | --- | --- | --- |
| `grok-4.7` | grok-4.7 (1) | xAI | GlobalStandard | Chat model while OpenAI is blocked (#13, #14) | **Yes** |
| `embed-v-4-0` | embed-v-4-0 (1) | Cohere | GlobalStandard | Embeddings for vector search (#12) | **Yes** |
| `chat-gpt-41-mini` | gpt-4.1-mini (2025-04-14) | OpenAI | Standard (regional: processed in Australia East) | Planned default chat model | Blocked |
| `chat-gpt-5-mini` | gpt-5-mini (2025-08-07) | OpenAI | GlobalStandard | Comparison model (#27) | Blocked |
| `embed-3-small` | text-embedding-3-small (1) | OpenAI | Standard | Embedding comparison | Blocked |

Grok and Cohere were first deployed in the portal. Bicep now describes them too, so a Bicep run keeps them as they are, apart from pinning the model version (`NoAutoUpgrade`, which the portal doesn't set).

Your Entra user gets data-plane roles on each resource (blob contributor, Cognitive Services user, Search index contributor, and so on), so local scripts work after `az login`. Keys are switched off everywhere.

Outside Bicep, set up by hand in #2: the resource group, and a budget alert `packcheck-monthly` (30 a month).

## Deploying

```bash
az login
export PACKCHECK_DEVELOPER_OBJECT_ID=$(az ad signed-in-user show --query id -o tsv)
az deployment group what-if -g rg-packcheck-demo --parameters infra/demo.bicepparam   # preview changes
az deployment group create  -g rg-packcheck-demo --parameters infra/demo.bicepparam -n packcheck-core
```

While #39 is open, add `PACKCHECK_DEPLOY_OPENAI_MODELS=false` in front of both commands, or Azure rejects the whole deployment. That skips only the OpenAI deployments; Grok and Cohere are still deployed.

The deployment's outputs are named like the `.env` settings (`AZURE_SEARCH_ENDPOINT` and so on), so they can be copied across:

```bash
az deployment group show -g rg-packcheck-demo -n packcheck-core --query properties.outputs
```

## Parameters (`main.bicep`)

| Parameter | Default | Meaning |
| --- | --- | --- |
| `environmentName` | — | Short name for tags (`demo`). |
| `developerPrincipalId` | empty | Your Entra object ID, for data-plane roles. From `PACKCHECK_DEVELOPER_OBJECT_ID`. |
| `searchSku` | `free` | `free` or `basic`. Only one free Search service is allowed per subscription. |
| `semanticSearch` | `disabled` | Semantic ranker plan: `disabled`, `free` or `standard`. |
| `modelDeployments` | — | The list above. Each item has `format` (provider) when it isn't OpenAI. |
| `deployOpenAiModels` | `true` | `false` skips the OpenAI deployments and keeps the rest (`PACKCHECK_DEPLOY_OPENAI_MODELS=false`). |
| `packContainerName` | `pack` | Blob container name. |

## Costs

About zero when idle. Every service here bills by use, except a Basic Search tier if we ever switch to it.

- **Document Intelligence:** a full parse of the pack (48 pages) is about AUD 0.65, and the parse cache means it's rarely repeated.
- **Models:** charged per token, nothing when unused. Grok 4.7 is about USD 2 per million tokens in and USD 6 out (third-party price trackers; check Cost Management). A question to /ask is about 1 US cent, and a full eval run a couple of dollars. Its hidden "thinking" is billed as output. Embedding the whole pack costs a fraction of a cent.
- **Search:** free tier, AUD 0.
