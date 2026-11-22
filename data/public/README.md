# Public source documents (not committed)

Regulatory, guidance and principal-contractor documents are downloaded here by script and are gitignored:

```bash
uv run python tools/fetch_public.py
```

| File | What it is |
| --- | --- |
| `sources.yaml` | The list: URL, publisher, licence, and what PackCheck uses each one for. Edit this to add a source. |
| `sources.lock.json` | Checksum, size and retrieval date of the version each document was fetched at (generated) |
| `SOURCES.md` | Human-readable list with licences (generated) |

Some documents are CC BY 4.0 (Queensland legislation, RSHQ, Safe Work Australia). Others are public but copyrighted (Queensland Hydro, MinRes) and are used locally only, never redistributed.

**When a publisher updates a document,** the script reports it as `CHANGED` rather than overwriting it, because the hand-checked requirements (#17) were made against the recorded version. Re-check anything built from it, then run with `--update` to accept the new version.

**Manual downloads.** Safe Work Australia's site refuses scripted downloads, so the script prints the page to download from and the file name to save it as. Once it's saved, the next run records its checksum like the others.
