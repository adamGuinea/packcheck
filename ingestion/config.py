"""Settings for ingestion, read from the environment and the repo's .env file.

Nothing secret lives here: Azure services are reached with Entra ID through
DefaultAzureCredential, which uses your `az login` session locally.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK_DIR = ROOT / "data" / "synthetic"
CACHE_DIR = ROOT / "data" / "cache" / "parsed"
SKIP_FILES = {"README.md"}


class SettingsError(RuntimeError):
    pass


def require(*keys: str) -> dict[str, str]:
    """Values for these settings from the environment or .env; SettingsError names any that are missing."""
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    missing = [k for k in keys if not os.environ.get(k, "").strip() or "<" in os.environ[k]]
    if missing:
        raise SettingsError(f"Set {', '.join(missing)} in .env (see .env.example and the Bicep outputs)")
    return {k: os.environ[k] for k in keys}


@dataclass(frozen=True)
class Settings:
    storage_account_url: str
    storage_container: str
    document_intelligence_endpoint: str
    document_intelligence_model: str

    @classmethod
    def load(cls) -> Settings:
        v = require("AZURE_STORAGE_ACCOUNT_URL", "AZURE_STORAGE_CONTAINER", "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
        return cls(
            storage_account_url=v["AZURE_STORAGE_ACCOUNT_URL"],
            storage_container=v["AZURE_STORAGE_CONTAINER"],
            document_intelligence_endpoint=v["AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT"],
            document_intelligence_model=os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_MODEL") or "prebuilt-layout",
        )


@dataclass(frozen=True)
class SearchSettings:
    endpoint: str
    index: str

    @classmethod
    def load(cls) -> SearchSettings:
        v = require("AZURE_SEARCH_ENDPOINT", "AZURE_SEARCH_INDEX")
        return cls(endpoint=v["AZURE_SEARCH_ENDPOINT"], index=v["AZURE_SEARCH_INDEX"])


@dataclass(frozen=True)
class EmbeddingSettings:
    """The embedding deployment, reached through Azure's OpenAI-compatible v1 API (any provider's model)."""

    endpoint: str
    deployment: str
    dimensions: int
    input_type: bool  # Cohere models embed questions and documents differently; OpenAI models don't

    @classmethod
    def load(cls) -> EmbeddingSettings:
        v = require("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
        return cls(
            endpoint=v["AZURE_OPENAI_ENDPOINT"],
            deployment=v["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"],
            dimensions=int(os.environ.get("AZURE_OPENAI_EMBEDDING_DIMENSIONS") or 1536),
            input_type=os.environ.get("AZURE_OPENAI_EMBEDDING_INPUT_TYPE", "").strip().lower() == "true",
        )


PROVIDERS = ("azure-openai", "foundry-claude")


@dataclass(frozen=True)
class ChatSettings:
    """The chat model. `azure-openai` is any deployment on Azure's OpenAI-compatible v1 API (OpenAI, Grok, ...)."""

    provider: str
    endpoint: str
    deployment: str

    @classmethod
    def load(cls) -> ChatSettings:
        require()  # loads .env
        provider = os.environ.get("MODEL_PROVIDER", "").strip() or "azure-openai"
        if provider == "azure-openai":
            v = require("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_CHAT_DEPLOYMENT")
            return cls(provider, v["AZURE_OPENAI_ENDPOINT"], v["AZURE_OPENAI_CHAT_DEPLOYMENT"])
        if provider == "foundry-claude":
            v = require("FOUNDRY_ENDPOINT", "FOUNDRY_CLAUDE_DEPLOYMENT")
            return cls(provider, v["FOUNDRY_ENDPOINT"], v["FOUNDRY_CLAUDE_DEPLOYMENT"])
        raise SettingsError(f"MODEL_PROVIDER must be one of {', '.join(PROVIDERS)}, not {provider!r}")


def credential():
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def pack_files(pack_dir: Path = PACK_DIR) -> list[Path]:
    """Every document in the pack, in a stable order."""
    return sorted(
        p for p in pack_dir.iterdir() if p.is_file() and p.name not in SKIP_FILES and not p.name.startswith(".")
    )
