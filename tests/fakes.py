"""Stand-ins for the OpenAI SDK client, so model code is tested without the network."""

from types import SimpleNamespace


class FakeEmbeddings:
    def __init__(self):
        self.calls = []

    def create(self, model, input, dimensions, extra_body):
        self.calls.append({"model": model, "input": list(input), "dimensions": dimensions, "extra_body": extra_body})
        data = [SimpleNamespace(index=i, embedding=[float(len(t)), 0.0]) for i, t in enumerate(input)]
        usage = SimpleNamespace(prompt_tokens=sum(len(t) for t in input))
        return SimpleNamespace(data=list(reversed(data)), model="fake-embed", usage=usage)  # out of order on purpose


class FakeCompletions:
    """Replies with `reply`. Usage mimics a reasoning model that leaves its thinking out of completion_tokens."""

    def __init__(self, reply="ok", finish_reason="stop", prompt=100, completion=10, reasoning=40, usage=True, empty=0):
        self.reply, self.finish_reason, self.with_usage = reply, finish_reason, usage
        self.empty = empty  # how many empty replies (no choices, no usage) to send first
        self.prompt, self.completion, self.reasoning = prompt, completion, reasoning
        self.calls = []

    def create(self, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        if len(self.calls) <= self.empty:
            return SimpleNamespace(choices=[], usage=None, model="fake-chat")
        usage = SimpleNamespace(
            prompt_tokens=self.prompt,
            completion_tokens=self.completion,
            total_tokens=self.prompt + self.completion + self.reasoning,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=self.reasoning),
        )
        message = SimpleNamespace(content=self.reply)
        choice = SimpleNamespace(message=message, finish_reason=self.finish_reason)
        return SimpleNamespace(choices=[choice], usage=usage if self.with_usage else None, model="fake-chat")


class FakeOpenAI:
    def __init__(self, **chat):
        self.embeddings = FakeEmbeddings()
        self.chat = SimpleNamespace(completions=FakeCompletions(**chat))
