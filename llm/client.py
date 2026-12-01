"""Chat and embedding models behind one small interface (#13).

    from llm import chat_model, embedding_model

    chat = chat_model()                           # from MODEL_PROVIDER and the deployment in .env
    result = chat.complete([{"role": "user", "content": "Hello"}])
    result.text, result.usage.output_tokens

    result = chat.complete(messages, schema=ANSWER_SCHEMA)   # strict JSON output, parsed into result.data

    vectors = embedding_model().embed(["some text"])

Which model is used is configuration, not code: MODEL_PROVIDER and the
deployment names in .env. `azure-openai` covers every model deployed on the
Foundry resource that Azure's OpenAI-compatible v1 API serves (OpenAI, xAI's
Grok, Cohere), called with an Entra token. `foundry-claude` is planned for the
comparison in #27.

Every call is logged: deployment, input and output tokens, reasoning tokens
and latency, to the `llm` logger and to data/cache/model-calls.jsonl. Output
tokens are counted as total minus input, because reasoning models bill their
hidden thinking as output and some (Grok) leave it out of completion_tokens.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from ingestion.config import ROOT, ChatSettings, EmbeddingSettings, credential

LOG_PATH = ROOT / "data" / "cache" / "model-calls.jsonl"
SCOPE = "https://cognitiveservices.azure.com/.default"
EMBED_BATCH = 96  # Cohere's limit per request
EMPTY_REPLY_WAITS = (10, 30, 60)  # seconds before each retry of an empty reply; they come in bursts
log = logging.getLogger("llm")
_log_lock = threading.Lock()  # calls can run in parallel (eval/run_qa.py); keep log lines whole


class ModelError(RuntimeError):
    """The model's reply can't be used: empty, cut off, or not the JSON that was asked for."""


@dataclass(frozen=True)
class Usage:
    kind: str  # chat | embedding
    provider: str
    deployment: str
    model: str | None  # what the service says it ran
    input_tokens: int
    output_tokens: int  # billed output, reasoning included
    reasoning_tokens: int
    latency_ms: int
    at: str


@dataclass(frozen=True)
class ChatResult:
    text: str
    data: dict | list | None  # the parsed JSON, when a schema was given
    finish_reason: str | None
    usage: Usage


def openai_client(endpoint: str):
    """An OpenAI SDK client for Azure's v1 endpoint, signed in with Entra ID (no keys)."""
    from azure.identity import get_bearer_token_provider
    from openai import OpenAI

    return OpenAI(
        base_url=endpoint.rstrip("/") + "/openai/v1/",
        api_key=get_bearer_token_provider(credential(), SCOPE),
    )


def record(usage: Usage, log_path: Path | None) -> None:
    log.info(
        "%s %s: %d in, %d out (%d reasoning), %d ms",
        usage.kind,
        usage.deployment,
        usage.input_tokens,
        usage.output_tokens,
        usage.reasoning_tokens,
        usage.latency_ms,
    )
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with _log_lock, log_path.open("a") as f:
            f.write(json.dumps(asdict(usage)) + "\n")


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


class AzureChat:
    """A chat deployment on Azure's OpenAI-compatible v1 API."""

    def __init__(self, settings: ChatSettings, client=None, log_path: Path | None = LOG_PATH):
        self.settings = settings
        self.client = client or openai_client(settings.endpoint)
        self.log_path = log_path

    def complete(
        self,
        messages: list[dict],
        *,
        schema: dict | None = None,
        schema_name: str = "answer",
        max_tokens: int | None = None,
    ) -> ChatResult:
        """One reply. With `schema` (a JSON Schema), the reply must match it strictly and is parsed into `data`."""
        extra = {}
        if schema:
            extra["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            }
        if max_tokens:
            extra["max_completion_tokens"] = max_tokens
        # Grok on Azure sometimes sends back an empty reply: no choices and no usage (#38). They come in bursts, so wait
        # and ask again rather than lose a long run (an audit, an eval) to one call.
        for attempt, wait in enumerate((*EMPTY_REPLY_WAITS, None)):
            start = time.perf_counter()
            r = self.client.chat.completions.create(model=self.settings.deployment, messages=messages, **extra)
            latency = round((time.perf_counter() - start) * 1000)
            if r.choices:
                break
            if wait is None:
                raise ModelError(f"{self.settings.deployment} sent an empty reply {attempt + 1} times")
            log.warning(
                "%s sent an empty reply after %d ms; asking again in %d s", self.settings.deployment, latency, wait
            )
            time.sleep(wait)

        # A reply can also come without usage. Log it as zero tokens; the checks below decide if the reply is usable.
        u = r.usage
        details = getattr(u, "completion_tokens_details", None)
        reasoning = (getattr(details, "reasoning_tokens", None) or 0) if details else 0
        prompt_tokens = getattr(u, "prompt_tokens", None) or 0
        total_tokens = getattr(u, "total_tokens", None)
        usage = Usage(
            kind="chat",
            provider=self.settings.provider,
            deployment=self.settings.deployment,
            model=r.model,
            input_tokens=prompt_tokens,
            output_tokens=(total_tokens - prompt_tokens)
            if total_tokens
            else (getattr(u, "completion_tokens", None) or 0),
            reasoning_tokens=reasoning,
            latency_ms=latency,
            at=now(),
        )
        record(usage, self.log_path)

        choice = r.choices[0]
        text = choice.message.content or ""
        if choice.finish_reason == "length":
            raise ModelError(
                f"{self.settings.deployment} ran out of tokens before finishing ({usage.output_tokens} out)"
            )
        data = None
        if schema:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                raise ModelError(f"{self.settings.deployment} didn't return valid JSON: {text[:200]!r}") from e
        return ChatResult(text=text, data=data, finish_reason=choice.finish_reason, usage=usage)


class AzureEmbeddings:
    """An embedding deployment on Azure's OpenAI-compatible v1 API."""

    def __init__(self, settings: EmbeddingSettings, client=None, log_path: Path | None = LOG_PATH):
        self.settings = settings
        self.client = client or openai_client(settings.endpoint)
        self.log_path = log_path

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        """Vectors for `texts`, in order. `kind` is "document" for chunks, "query" for questions."""
        extra = {"input_type": kind} if self.settings.input_type else None
        out: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            start = time.perf_counter()
            r = self.client.embeddings.create(
                model=self.settings.deployment,
                input=texts[i : i + EMBED_BATCH],
                dimensions=self.settings.dimensions,
                extra_body=extra,
            )
            out += [d.embedding for d in sorted(r.data, key=lambda d: d.index)]
            u = getattr(r, "usage", None)
            record(
                Usage(
                    kind="embedding",
                    provider="azure-openai",
                    deployment=self.settings.deployment,
                    model=getattr(r, "model", None),
                    input_tokens=getattr(u, "prompt_tokens", 0) or 0,
                    output_tokens=0,
                    reasoning_tokens=0,
                    latency_ms=round((time.perf_counter() - start) * 1000),
                    at=now(),
                ),
                self.log_path,
            )
        return out


def chat_model(settings: ChatSettings | None = None, **kwargs):
    """The chat model the configuration names."""
    settings = settings or ChatSettings.load()
    if settings.provider == "azure-openai":
        return AzureChat(settings, **kwargs)
    raise NotImplementedError(
        f"MODEL_PROVIDER={settings.provider} is planned for the model comparison (#27) but not built yet"
    )


def embedding_model(settings: EmbeddingSettings | None = None, **kwargs) -> AzureEmbeddings:
    return AzureEmbeddings(settings or EmbeddingSettings.load(), **kwargs)
