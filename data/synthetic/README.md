# Synthetic supplier pack

Every document in this folder belongs to a **fictional company** and is marked "SAMPLE – fictional company". Names, ABNs, licence numbers and policy numbers are invented and use deliberately fake formats.

The files here are generated. Don't edit them directly: change the sources in `tools/synthpack/content/` or `tools/synthpack/register.yaml`, then run:

```bash
.venv/bin/python tools/synthpack/check.py && .venv/bin/python tools/synthpack/build.py
```

The people, numbers and formats every document follows are in `docs/supplier-profile.md`.

The pack contains known, deliberately planted defects. They are listed in `eval/defects.csv` and are the ground truth for evaluation, so don't "fix" them.

**Hard rule:** nothing here is copied or adapted from a real company's internal documents, whether an employer's, a client's or anyone else's, even redacted. Documents are drafted from public templates and regulator guidance only.
