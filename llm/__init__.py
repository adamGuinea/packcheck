"""One way to call any model (#13). See llm/README.md."""

from llm.client import (
    LOG_PATH,
    AzureChat,
    AzureEmbeddings,
    ChatResult,
    ModelError,
    Usage,
    chat_model,
    embedding_model,
)

__all__ = [
    "LOG_PATH",
    "AzureChat",
    "AzureEmbeddings",
    "ChatResult",
    "ModelError",
    "Usage",
    "chat_model",
    "embedding_model",
]
