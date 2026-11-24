# Synthetic pack generator

Builds the fictional supplier's document pack (`data/synthetic/`, 42 files) and the defect ground truth (`eval/defects.csv`) from hand-written sources. PackCheck is tested against this pack, so it has to be realistic and its defects exactly known. Why it's built this way: [DECISIONS.md](DECISIONS.md).

**Hard rule:** nothing here is copied or adapted from a real company's documents, even redacted. Everything is drafted from public templates and regulator guidance.

## Commands

```bash
uv run python tools/synthpack/check.py                    # consistency checks; run before every build
uv run python tools/synthpack/build.py                    # seeded pack + eval/defects.csv
uv run python tools/synthpack/build.py --clean            # defect-free pack -> data/cache/clean-pack/
uv run python tools/synthpack/build.py swms-heights hse-policy   # rebuild just these documents
uv run python eval/build_qa.py                            # then re-validate the Q&A set against the new pack
```

Never edit `data/synthetic/` or `eval/defects.csv` directly. CI rebuilds both and fails if they differ from what's committed.

## Files

| File | What it is |
| --- | --- |
| `register.yaml` | The document register: every document's number, title, revision, dates, owner, format and (deliberately messy) file name. The **clean baseline**. Also sets the check date. |
| `content/<id>.md` | The text of each Word or PDF document, in a small Markdown subset (headings, paragraphs, bullets, pipe tables, `\pagebreak`). Placeholders like `{{number}}` and `{{review}}` are filled from the register. |
| `content/<id>.yaml` | Excel workbooks: sheets of columns and rows. |
| `defects.yaml` | The 19 seeded defects, as find-and-replace patches on the clean sources, each with its expected status and evidence. |
| `mess.yaml` | What makes the pack look real: 7 PDFs turned into image-only scans, 3 phone photos, byte-identical copies. |
| `build.py` | Renders Word (python-docx), PDF (reportlab) and Excel (openpyxl), applies defects, then messiness, and writes `defects.csv`. |
| `mess.py` | The scan and photo effects (rotation, grain, perspective). Seeded from the file name, so rebuilds are identical. |
| `check.py` | Checks the sources: no review date before the check date unless it's a recorded defect, every worker ID exists, SWMS sign-ons are after issue, every patch applies exactly. |

The people, roles, tickets and numbering formats every document must agree with are in [docs/supplier-profile.md](../../docs/supplier-profile.md).

## Changing the pack

1. Edit the source (`content/`, `register.yaml`) or a defect (`defects.yaml`).
2. `check.py`, then `build.py`, then `eval/build_qa.py`.
3. If a document's text changed, re-parse it (`ingestion.parse` only re-bills changed files), re-chunk and re-index. Then re-run the tests and `eval/retrieval.py`.

Adding or changing a defect changes the ground truth, so note it in the commit message.

## Public documents

`tools/fetch_public.py` downloads the regulator, guidance and principal-contractor documents into `data/public/`. They're never committed. See [data/public/README.md](../../data/public/README.md).
