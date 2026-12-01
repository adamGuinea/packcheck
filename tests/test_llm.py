"""The model client (#13): settings, structured output, usage logging. No network."""

import json

import pytest
from fakes import FakeOpenAI

import llm
from ingestion import config

SETTINGS = config.ChatSettings("azure-openai", "https://x.openai.azure.com/", "grok-4.7")
SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
    "additionalProperties": False,
}


def test_plain_reply_and_usage(tmp_path):
    fake = FakeOpenAI(reply="ready")
    log = tmp_path / "calls.jsonl"
    result = llm.AzureChat(SETTINGS, client=fake, log_path=log).complete([{"role": "user", "content": "hi"}])
    assert result.text == "ready" and result.data is None
    call = fake.chat.completions.calls[0]
    assert call["model"] == "grok-4.7" and "response_format" not in call
    u = result.usage
    assert (u.input_tokens, u.output_tokens, u.reasoning_tokens) == (100, 50, 40), "reasoning counts as output"
    logged = json.loads(log.read_text())
    assert logged["deployment"] == "grok-4.7" and logged["output_tokens"] == 50 and logged["latency_ms"] >= 0


def test_schema_is_strict_and_parsed():
    fake = FakeOpenAI(reply='{"answer": "30 June 2027"}')
    chat = llm.AzureChat(SETTINGS, client=fake, log_path=None)
    result = chat.complete([{"role": "user", "content": "q"}], schema=SCHEMA, max_tokens=500)
    assert result.data == {"answer": "30 June 2027"}
    call = fake.chat.completions.calls[0]
    assert call["response_format"]["json_schema"] == {"name": "answer", "strict": True, "schema": SCHEMA}
    assert call["max_completion_tokens"] == 500


def test_a_reply_without_usage_is_logged_as_zero_tokens(tmp_path):
    fake = FakeOpenAI(reply='{"answer": "yes"}', usage=False)
    log = tmp_path / "calls.jsonl"
    result = llm.AzureChat(SETTINGS, client=fake, log_path=log).complete(
        [{"role": "user", "content": "q"}], schema=SCHEMA
    )
    assert result.data == {"answer": "yes"}
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.reasoning_tokens) == (0, 0, 0)
    assert json.loads(log.read_text())["input_tokens"] == 0


def test_empty_replies_are_asked_again_after_a_wait_then_raise(monkeypatch):
    waits = []
    monkeypatch.setattr(llm.client.time, "sleep", waits.append)
    fake = FakeOpenAI(reply='{"answer": "yes"}', empty=2)
    chat = llm.AzureChat(SETTINGS, client=fake, log_path=None)
    assert chat.complete([{"role": "user", "content": "q"}], schema=SCHEMA).data == {"answer": "yes"}
    assert len(fake.chat.completions.calls) == 3 and waits == [10, 30]
    chat = llm.AzureChat(SETTINGS, client=FakeOpenAI(empty=4), log_path=None)
    with pytest.raises(llm.ModelError, match="empty reply 4 times"):
        chat.complete([{"role": "user", "content": "q"}])


def test_bad_json_and_cut_off_replies_raise():
    chat = llm.AzureChat(SETTINGS, client=FakeOpenAI(reply="not json"), log_path=None)
    with pytest.raises(llm.ModelError, match="valid JSON"):
        chat.complete([{"role": "user", "content": "q"}], schema=SCHEMA)
    chat = llm.AzureChat(SETTINGS, client=FakeOpenAI(reply='{"ans', finish_reason="length"), log_path=None)
    with pytest.raises(llm.ModelError, match="ran out of tokens"):
        chat.complete([{"role": "user", "content": "q"}], schema=SCHEMA)


def test_embeddings_keep_order_and_send_input_type_only_when_set(tmp_path):
    fake = FakeOpenAI()
    plain = config.EmbeddingSettings("https://x", "embed", 2, input_type=False)
    log = tmp_path / "calls.jsonl"
    assert llm.AzureEmbeddings(plain, client=fake, log_path=log).embed(["a", "bbb"], "query") == [
        [1.0, 0.0],
        [3.0, 0.0],
    ]
    assert fake.embeddings.calls[-1]["extra_body"] is None
    assert json.loads(log.read_text())["kind"] == "embedding"
    typed = config.EmbeddingSettings("https://x", "embed", 2, input_type=True)
    llm.AzureEmbeddings(typed, client=fake, log_path=None).embed(["a"], "query")
    assert fake.embeddings.calls[-1]["extra_body"] == {"input_type": "query"}


def test_provider_comes_from_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)  # no .env there
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://x.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "grok-4.7")
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    assert config.ChatSettings.load() == SETTINGS
    monkeypatch.setenv("MODEL_PROVIDER", "foundry-claude")
    monkeypatch.setenv("FOUNDRY_ENDPOINT", "https://x.services.ai.azure.com/")
    monkeypatch.setenv("FOUNDRY_CLAUDE_DEPLOYMENT", "claude")
    with pytest.raises(NotImplementedError, match="#27"):
        llm.chat_model()
    monkeypatch.setenv("MODEL_PROVIDER", "magic")
    with pytest.raises(config.SettingsError, match="MODEL_PROVIDER"):
        config.ChatSettings.load()
