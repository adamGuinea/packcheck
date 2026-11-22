# Synthetic supplier pack

Every document in this folder belongs to a **fictional company** and is marked "SAMPLE – fictional company". Names, ABNs, licence numbers and policy numbers are invented and use deliberately fake formats.

The files here are generated. Don't edit them directly: change the sources in `tools/synthpack/content/` or `tools/synthpack/register.yaml`, then run:

```bash
uv run python tools/synthpack/check.py && uv run python tools/synthpack/build.py
```

The people, numbers and formats every document follows are in `docs/supplier-profile.md`.

The pack is deliberately messy, like a real one (`tools/synthpack/mess.yaml`):

- **Scans:** 7 PDFs are image-only "print and scan" copies, slightly crooked and grainy, with no text layer. Their text can only be read with OCR.
- **Phone photos:** 3 certificates also appear as `IMG_*.jpg` photos taken on a desk.
- **Duplicates:** an exact copy of the WorkCover certificate and of the hose SWMS, plus the superseded SMP Rev A beside Rev B.
- **File names:** inconsistent on purpose, such as `SWMS - Heights v3 FINAL (2).docx`.

The pack contains known, deliberately planted defects. They are listed in `eval/defects.csv` and are the ground truth for evaluation, so don't "fix" them.

**Hard rule:** nothing here is copied or adapted from a real company's internal documents, whether an employer's, a client's or anyone else's, even redacted. Documents are drafted from public templates and regulator guidance only.
