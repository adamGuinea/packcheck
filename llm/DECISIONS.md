# Model client decisions

Why model calls work the way they do, in Python and .NET. Add a new entry rather than rewriting an old one; mark reversed ones **Replaced by LLM-n**.

## LLM-1 One API for every provider: Azure's OpenAI-compatible v1 endpoint (#13)

**Decision.** Chat and embedding calls go to `<resource>/openai/v1/` using the OpenAI SDK (Python `openai`; .NET `OpenAI` with Microsoft.Extensions.AI), signed in with an Entra token. The deployment name picks the model.

**Why.** On a Foundry resource this one endpoint serves OpenAI, xAI (Grok) and Cohere models alike, so one client covers them all. That's what lets us run on Grok and Cohere while OpenAI is blocked (#39), and switch back with a `.env` change. Keyless calls are tested for both (ING-16).

**Not covered.** Claude on Foundry uses Anthropic's own Messages API, not this one. `MODEL_PROVIDER=foundry-claude` is reserved for it and fails clearly until it's built for the comparison (#27).

## LLM-2 Settings are flat names shared by Python and .NET (#13)

**Decision.** Both sides read `MODEL_PROVIDER`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_CHAT_DEPLOYMENT` and so on. Locally they come from the repo's `.env` (the API loads it in Development), and in Azure from app settings (#30).

**Why.** One settings file, one set of names, and no chance of the API and the evaluation quietly using different models. The names match the Bicep outputs.

## LLM-3 Count output tokens as total minus input (#13)

**Decision.** Logged output tokens = `total_tokens - prompt_tokens`, with reasoning tokens shown separately.

**Why.** Reasoning models bill their hidden thinking as output. OpenAI counts it inside `completion_tokens`; Grok doesn't. In one call Grok reported 15 completion tokens and 132 reasoning tokens, so `completion_tokens` alone would make cost look about 10× too low. Total minus input is right for both.

## LLM-4 Structured output is strict JSON Schema, and failures raise (#13, #14)

**Decision.** When a schema is given, the request uses `response_format: json_schema` with `strict: true`. Invalid JSON or a reply cut off at the token limit raises `ModelError` (Python) rather than returning something half-parsed.

**Why.** /ask's citations (#14) and the gap checker's findings (#18) are only reliable if the reply is guaranteed to have the right shape. Grok 4.7 supports strict schemas (tested). A clear failure is easier to count in the evaluation than a silently wrong answer.

## LLM-5 Log every call, locally to a file (#13)

**Decision.** Python appends one JSON line per call to `data/cache/model-calls.jsonl` and logs to the `llm` logger. .NET logs the same fields through `ILogger` (App Insights picks them up once deployed, #30).

**Why.** The issue asks for tokens and latency per call. #36 and #27 need them to report cost and speed per model. A file is enough locally. No prices are hard-coded: they change, and the published Grok rate came from third-party trackers. Cost is worked out from the token counts in the reports.

## LLM-6 .NET uses Microsoft.Extensions.AI's interfaces, not our own (#13)

**Decision.** The API depends on `IChatClient` and `IEmbeddingGenerator<string, Embedding<float>>` from Microsoft.Extensions.AI, rather than the `IChatModel` / `IEmbeddingModel` the issue sketched.

**Why.** They're Microsoft's standard abstractions for exactly this. Adapters exist for OpenAI-compatible endpoints and for Anthropic's SDK, so Claude can slot in later. Usage logging is a small wrapper class (a "delegating client"), and tests can use a fake. Writing our own interfaces would just re-create these.

## LLM-7 Live tests are opt-in (#13)

**Decision.** Tests that call real models are skipped unless `PACKCHECK_LIVE_MODELS=1` (.NET), or run by hand with `python -m llm` (Python). Everything else uses fakes.

**Why.** CI has no Azure sign-in, and every call costs money, however little. The fakes cover the logic. The live tests prove the wiring, and are worth running after any model or settings change.

## LLM-8 Keep grok-4.7 for /ask after trying cheaper Grok models (#27, first pass)

**Decision.** /ask stays on `grok-4.7`. Three cheaper Grok models are deployed for comparison: `grok-4-1-fast-reasoning`, `grok-4-1-fast-non-reasoning` and `grok-4-20-non-reasoning`.

**Why.** On all 79 questions, with grok-4.7 judging every run, the cheaper models passed 44 to 53, against grok-4.7's 68. That's far outside the ±2 between runs. They dropped conditions, paraphrased quotes, and (the non-reasoning ones) got facts wrong. One answered an unanswerable question. At about 1 US cent a question, grok-4.7's accuracy is worth the price. Details: [docs/model-comparison.md](../docs/model-comparison.md).

**Extraction too (#17).** `grok-4-1-fast-reasoning` came close to grok-4.7 on the Queensland Hydro guide (94% recall against 98%) for about a twentieth of the cost. On the MinRes procedure it found 66% against 85%, so extraction stays on grok-4.7 as well.

**Revisit** in #27 with other providers (Claude through Foundry, GPT once #39 is fixed), and if a cheaper model is tuned with its own prompt.

## LLM-9 Wait and ask again when a reply comes back empty (#38)

**Decision.** If a chat reply has no choices, the Python client waits 10, 30 and then 60 seconds and asks again, and raises `ModelError` after the fourth empty reply. A reply that has an answer but no token counts is logged as zero tokens and used if it passes the usual checks (LLM-4).

**Why.** On 30 November and 1 December 2026, Azure sent grok-4.7 replies with no choices and no usage, in bursts, with a normal 200 status. Small test calls were fine, and the deployment's limit hadn't changed (50 requests and 50,000 tokens a minute). Two document audit runs crashed on one empty reply each, about USD 1.30 between them. With the waits, the next audit hit 16 empty replies and finished. Asking again straight away wasn't enough: one call got three empty replies in a row.

**Alternatives.** Retrying inside each caller (the audit, the evals) would repeat the same code everywhere. Making the audit save its progress would avoid paying twice, but it doesn't fix the cause.

**Revisit** if empty replies keep happening (raise it with Azure support), and in #43, which adds the same retry to the .NET client. The API's gap check got two empty replies in the same Gate 2 run, and those requirements came back as errors.
