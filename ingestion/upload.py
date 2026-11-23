"""Upload the supplier pack to blob storage (#10).

    uv run python -m ingestion.upload

Skips files whose content is already in the container (compared by MD5),
so re-running uploads only what changed. Blobs not in the pack are reported,
not deleted.
"""

from __future__ import annotations

import hashlib
import mimetypes
import sys

from ingestion.config import Settings, SettingsError, credential, pack_files

mimetypes.add_type("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx")
mimetypes.add_type("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx")


def main() -> int:
    from azure.storage.blob import BlobServiceClient, ContentSettings

    try:
        settings = Settings.load()
    except SettingsError as e:
        print(e)
        return 1
    service = BlobServiceClient(settings.storage_account_url, credential=credential())
    container = service.get_container_client(settings.storage_container)
    existing = {b.name: b.content_settings.content_md5 for b in container.list_blobs()}

    uploaded = skipped = 0
    for path in pack_files():
        data = path.read_bytes()
        md5 = hashlib.md5(data).digest()
        if existing.get(path.name) and bytes(existing[path.name]) == md5:
            skipped += 1
            continue
        container.upload_blob(
            path.name,
            data,
            overwrite=True,
            content_settings=ContentSettings(
                content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", content_md5=md5
            ),
        )
        uploaded += 1
        print(f"  uploaded {path.name}")

    stray = sorted(set(existing) - {p.name for p in pack_files()})
    for name in stray:
        print(f"  note: {name} is in the container but not in the pack")
    print(f"{uploaded} uploaded, {skipped} already up to date, {len(stray)} not in the pack")
    return 0


if __name__ == "__main__":
    sys.exit(main())
