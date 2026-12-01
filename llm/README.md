# Model client (Python)

One small interface for calling chat and embedding models, so the model is chosen by configuration, not code (#13). Used by ingestion (embeddings) and, from #36, by the evaluation (the answer judge). The API has the same thing in .NET: see [src/api/README.md](../src/api/README.md). Why it's built this way: [DECISIONS.md](DECISIONS.md).

## Using it

```python
from llm import chat_model, embedding_model

chat = chat_model()  # the model .env names
result = chat.complete(
    [
        {"role": "system", "content": "Answer only from the passages."},
        {"role": "user", "content": "..."},
    ]
)
result.text, result.usage.output_tokens

result = chat.complete(messages, schema=ANSWER_SCHEMA)  # strict JSON, parsed into result.data
vectors = embedding_model().embed(["some text"], "query")
```

Check the configured models answer (costs a fraction of a cent):

```bash
uv run python -m llm
uv run python -m llm "Say hello in five words"
```

## Settings (`.env`)

| Setting | Today | Meaning |
| --- | --- | --- |
| `MODEL_PROVIDER` | `azure-openai` | `azure-openai`: any deployment Azure's OpenAI-compatible v1 API serves (OpenAI, xAI's Grok, Cohere). `foundry-claude`: planned for #27, not built. |
| `AZURE_OPENAI_ENDPOINT` | `https://ai-packcheck-….openai.azure.com/` | The Foundry resource. The client adds `/openai/v1/`. |
| `AZURE_OPENAI_CHAT_DEPLOYMENT` | `grok-4.7` | Chat deployment name. |
| `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | `embed-v-4-0` | Embedding deployment name. |
| `AZURE_OPENAI_EMBEDDING_DIMENSIONS` | `1536` | Vector size. |
| `AZURE_OPENAI_EMBEDDING_INPUT_TYPE` | `false` | Send Cohere's query/document type (ING-17). |

Switching model means changing a deployment name. Nothing in the code names a model.

## What it does on every call

- **Signs in with Entra ID** (your `az login`), never a key.
- **Strict JSON when asked:** pass a JSON Schema as `schema` and the reply must match it. It's parsed into `result.data`. Invalid JSON or a reply cut off by the token limit raises `ModelError` instead of returning half an answer. An empty reply (Azure sometimes sends these in bursts) is asked again after 10, 30 and 60 seconds before it raises (LLM-9).
- **Logs usage:** deployment, model, input tokens, output tokens, reasoning tokens and latency. It goes to the `llm` logger and one line per call in `data/cache/model-calls.jsonl` (gitignored). #36 and #27 use this for cost.

**Output tokens are counted as total minus input.** Reasoning models like Grok 4.7 "think" before answering, and that thinking is billed as output. Grok leaves it out of `completion_tokens`: a reply of 15 visible tokens came with 132 reasoning tokens. Counting total minus input gets the billed figure for every provider.

## Files

| File | Contents |
| --- | --- |
| `client.py` | `AzureChat`, `AzureEmbeddings`, `ChatResult`, `Usage`, `ModelError`, and the `chat_model()` / `embedding_model()` factories |
| `__main__.py` | The `python -m llm` check |

Settings classes (`ChatSettings`, `EmbeddingSettings`) live in `ingestion/config.py` with the others. Tests: `tests/test_llm.py`, with a fake OpenAI client in `tests/fakes.py`.
