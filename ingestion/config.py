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


@dataclass(frozen=True)
class Settings:
    storage_account_url: str
    storage_container: str
    document_intelligence_endpoint: str
    document_intelligence_model: str

    @classmethod
    def load(cls) -> Settings:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
        missing = [
            k
            for k in ("AZURE_STORAGE_ACCOUNT_URL", "AZURE_STORAGE_CONTAINER", "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
            if not os.environ.get(k, "").strip() or "<" in os.environ[k]
        ]
        if missing:
            raise SettingsError(f"Set {', '.join(missing)} in .env (see .env.example and the Bicep outputs)")
        return cls(
            storage_account_url=os.environ["AZURE_STORAGE_ACCOUNT_URL"],
            storage_container=os.environ["AZURE_STORAGE_CONTAINER"],
            document_intelligence_endpoint=os.environ["AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT"],
            document_intelligence_model=os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_MODEL") or "prebuilt-layout",
        )


def credential():
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def pack_files(pack_dir: Path = PACK_DIR) -> list[Path]:
    """Every document in the pack, in a stable order."""
    return sorted(
        p for p in pack_dir.iterdir() if p.is_file() and p.name not in SKIP_FILES and not p.name.startswith(".")
    )
