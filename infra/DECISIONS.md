# Infrastructure decisions

Why the Azure setup is the way it is. Add a new entry rather than rewriting an old one; mark reversed ones **Replaced by INF-n**.

## INF-1 Bicep, one resource group, Australia East (#3)

**Decision.** Everything is in Bicep (`infra/`), deployed into `rg-packcheck-demo` in Australia East.

**Why.** Infrastructure as code: the environment can be rebuilt from empty, and what-if shows any drift. Bicep is Azure's own language and needs nothing extra installed. Australia East keeps the documents and their processing in Australia.

## INF-2 No keys anywhere; Entra ID only (#3)

**Decision.** Key and shared-key access is disabled on every resource (`disableLocalAuth`, `allowSharedKeyAccess: false`). Access is through Entra roles: your user locally, managed identities in Azure (#30).

**Why.** No secret can leak from `.env`, logs or the repo, and there's nothing to rotate. It's also what a security reviewer at a mining company expects to see.

## INF-3 Free Search tier while prototyping (#3)

**Decision.** AI Search runs on the free tier.

**Why.** 158 chunks fit easily (free allows 50 MB). Basic costs about USD 75 a month for capacity we don't need. Vector and hybrid search work on free.

**Limits.** One free Search service per subscription. No SLA. Microsoft may delete a free service after a long idle period: the index rebuilds in seconds from the chunk cache, so that's an annoyance, not a loss.

**Revisit if** the semantic ranker proves worth it and the free tier can't run it (see ING-14 in ingestion/DECISIONS.md), or at deployment for real users (#30).

## INF-4 Document Intelligence on S0, not the free F0 (#3)

**Decision.** Pay-per-page S0.

**Why.** F0 only reads the first 2 pages of each document. A full pack parse on S0 costs under a dollar.

## INF-5 An AI Services (Foundry) resource rather than a plain Azure OpenAI one (#3)

**Decision.** Models are deployed on a `kind: AIServices` account, with a Foundry project.

**Why.** It hosts Azure OpenAI models and other providers' models (Claude via Microsoft Foundry is planned for the comparison in #13 and #27), behind one Entra-secured endpoint. The project is what the Foundry portal (ai.azure.com) works inside.

## INF-6 Three model deployments, named for what they are (#3)

**Decision.** `chat-gpt-41-mini` (Standard), `chat-gpt-5-mini` (GlobalStandard) and `embed-3-small` (Standard).

**Why.**
- **gpt-4.1-mini on a regional deployment** as the default: processing stays in Australia East.
- **gpt-5-mini on a global deployment** as a comparison: newer, but processed wherever Azure has capacity. The trade-off between data residency and model quality is part of what #27 measures.
- **text-embedding-3-small:** the cheapest current OpenAI embedding model. With 158 chunks the cost is negligible either way. A larger model can be compared later.
- **Names say the model**, so a log line or config value is unambiguous. The code reads deployment names from `.env`, never model names.

**Capacity** (tokens per minute, in thousands) is 50 for chat and 100 for embeddings, which is plenty for one developer and an eval run.

## INF-7 A switch to deploy without models (#39) — **Replaced by INF-10**

**Decision.** `deployModels` (`PACKCHECK_DEPLOY_MODELS=false`) creates everything except the model deployments.

**Why.** Since 2026-11-23, Azure's risk check rejects OpenAI model deployments on this subscription with error **715-123420** ("unusual activity for your account"). One portal deployment got through once, briefly; CLI and Bicep attempts all fail. Without the switch, the whole deployment fails. The likely trigger is the account's history (cancelled subscriptions, a payment method that expired and was replaced).

**Not done, on purpose.** No workarounds: no new subscription, different client or anything else meant to dodge the check. The fix goes through Microsoft: a Billing / Subscription management support request (the Basic plan doesn't allow technical tickets). Tracking IDs are on #39.

**When unblocked.** Run the deployment without the switch, fill the deployment names into `.env`, and close #39.

## INF-8 The Foundry account has a system identity and project management on (#39)

**Decision.** The AI Services account has a system-assigned managed identity and `allowProjectManagement: true`, and Bicep creates the Foundry project (`ai-packcheck-…-project`).

**Why.** The portal required a project before it would deploy a model, and creating one turned these settings on. Bicep now matches the portal, so a later Bicep run doesn't undo them. Whether the project had anything to do with the one successful deployment is unknown.

## INF-9 Budget alert outside Bicep (#2)

**Decision.** A monthly budget alert (`packcheck-monthly`) was set up by hand with the subscription.

**Why.** It belongs to the subscription, not the app, and it has to exist before anything is deployed.

## INF-10 The switch skips only OpenAI models (#39)

**Decision.** `deployOpenAiModels` (`PACKCHECK_DEPLOY_OPENAI_MODELS=false`) leaves out deployments whose `format` is OpenAI and deploys the rest. Each deployment in `demo.bicepparam` names its provider in `format` (default OpenAI).

**Why.** The block only hits OpenAI models: Grok (xAI) and Cohere deploy fine. Skipping everything would leave Bicep unable to manage the models we're actually using.

## INF-11 Grok and Cohere while OpenAI models are blocked (#12, #13, #39)

**Decision.** `grok-4.7` (xAI) is the chat model and `embed-v-4-0` (Cohere) the embedding model until #39 unblocks. Both GlobalStandard, deployed first in the portal (2026-11-24), and now in Bicep.

**Why.** They're ordinary deployments of other providers' models on the same resource, not a way around the block, and they let #12–#15 go ahead instead of waiting on Microsoft. Because everything is called through one OpenAI-compatible API by deployment name (ING-16), switching to the GPT models later is a `.env` change.

**Trade-offs.**
- **Global deployments,** so requests may be processed outside Australia. Fine for the fictional pack; not for a real customer without a regional option.
- **Grok 4.7 is a reasoning model.** Its hidden thinking is billed as output tokens and adds latency. About USD 2 / 6 per million tokens in / out (third-party trackers), so about 1 US cent per question.
- **Not the planned models.** The OpenAI ones stay in Bicep and in the comparison plan (#27).

**Revisit when** #39 unblocks: compare on the same test set and keep whichever scores better for the cost.
