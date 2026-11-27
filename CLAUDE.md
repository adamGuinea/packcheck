# PackCheck: notes for Claude sessions

PackCheck is a RAG app that checks a mining-services supplier's compliance pack against a principal contractor's prequalification requirements, with page-level citations. It's a portfolio and demo project.

**Start by reading [docs/STATUS.md](docs/STATUS.md)** (where things are, what's blocked, what's next). Then read the README and DECISIONS file for the area you're touching. [docs/how-it-works.md](docs/how-it-works.md) explains the pipeline and jargon.

## Rules

- **No real company material, ever.** Nothing from any employer or client, even redacted. The pack is fictional (docs/supplier-profile.md). Don't name the developer's employer or clients anywhere in the repo.
- **Third-party copyrighted documents are never committed.** `data/public/` is downloaded by script and gitignored.
- **Entra ID only.** No keys, secrets or connection strings in code, `.env` or Bicep.
- **Don't work around Azure's risk block** on model deployments (#39): no new subscriptions, spoofed clients or similar. It goes through Microsoft support.
- **Git:** commit and push straight to `main`, no branches or PRs, and only when the user asks. Reference the issue (`Closes #N`, or `Refs #N` to keep it open).
- **Planted defects are ground truth.** Never "fix" them in the pack (`tools/synthpack/defects.yaml`, `eval/defects.csv`).

## Workflow

The user works issue by issue: "Start #N", then "Commit and close #N". On closing an issue:

1. Tick its checklist and comment with what was done and any results.
2. Update docs/STATUS.md.
3. Add a decision entry to the area's DECISIONS.md for any non-obvious choice: what, why, alternatives, when to revisit.

The user is learning RAG as they go. Explain in plain English and keep the docs readable for someone new to it.

## Commands

`uv` may not be on the PATH: use `.venv/bin/uv`.

```bash
.venv/bin/uv run ruff check . && .venv/bin/uv run ruff format --check . && .venv/bin/uv run pytest
.venv/bin/uv run python -m llm     # are the models answering? (a fraction of a cent)
cd src/api && dotnet test
cd src/web && npm test && npm run build
```

Full command list: README.md.
