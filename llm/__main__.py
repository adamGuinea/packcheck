"""Check the configured models answer (#13).

    uv run python -m llm "Say hello in five words"   # one chat call and one embedding call, with usage

Costs a fraction of a cent.
"""

import sys

from ingestion.config import SettingsError
from llm import chat_model, embedding_model


def main(argv: list[str]) -> int:
    prompt = " ".join(argv) or "Reply with the single word: ready"
    try:
        chat, embedder = chat_model(), embedding_model()
    except (SettingsError, NotImplementedError) as e:
        print(e)
        return 1
    result = chat.complete([{"role": "user", "content": prompt}])
    u = result.usage
    print(f"chat  {u.deployment} ({u.model}): {result.text!r}")
    print(f"      {u.input_tokens} in, {u.output_tokens} out ({u.reasoning_tokens} reasoning), {u.latency_ms} ms")
    vector = embedder.embed([prompt], "query")[0]
    print(f"embed {embedder.settings.deployment}: {len(vector)} dimensions")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
