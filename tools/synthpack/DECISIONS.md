# Synthetic pack decisions

Why the test pack is built the way it is. Add a new entry rather than rewriting an old one; mark reversed ones **Replaced by SP-n**.

## SP-1 A fictional supplier, never real documents (#5, #6)

**Decision.** The pack belongs to Isaac Valley Hydraulics, an invented Bowen Basin hydraulics contractor. No real company's documents are used, even redacted. That includes any employer's, any client's and anyone else's.

**Why.** Real compliance packs hold personal details and confidential business information. A public portfolio repo can't contain them, and redaction is easy to get wrong. A fictional pack can be published, shown in a demo and changed freely.

**How it stays safe.** Every page has a "SAMPLE – fictional company" footer, and certificates have a watermark. Identifiers use deliberately fake formats (ABN 00 000 000 017, `SAMPLE-` policy numbers). Phone numbers come from ACMA's fictional range. Emails use `example.com`.

## SP-2 Generated from sources, not hand-made files (#6)

**Decision.** Documents are written as Markdown/YAML and rendered to Word, PDF and Excel by `build.py`. Shared metadata (numbers, revisions, dates, owners) lives once, in `register.yaml`.

**Why.** Forty hand-made Word files would drift out of step with each other. With one register, a review date changes in one place. The sources can be diffed and reviewed in Git, and the whole pack rebuilds in seconds.

## SP-3 Defects are patches over a clean baseline (#7)

**Decision.** The sources are defect-free. `defects.yaml` holds each defect as exact find-and-replace edits, applied at build time.

**Why.** It makes the ground truth exact: every defect is written down, with its expected status and evidence, so the gap checker can be scored precisely. `check.py` can then fail on any *unrecorded* problem. It also gives a clean pack for free (`--clean`), for measuring false positives.

**Mix.** 15 defects (6 Expired, 8 Partial, 1 Missing), 1 expiring soon, 1 that's only readable through OCR, and 2 decoys. Several need two documents to spot, like a SWMS contradicting its procedure. That's what tests cross-document reasoning.

## SP-4 Realistically messy, but reproducible (#8)

**Decision.** Seven PDFs are image-only scans (crooked, grainy, no text layer). Three certificates also appear as phone photos. There are exact duplicates, a superseded revision beside the current one, and inconsistent file names (`SWMS - Heights v3 FINAL (2).docx`). Every effect is seeded from the file name.

**Why.** Real packs look like this, and a clean demo pack would hide the hard parts: OCR, duplicates crowding search results, old revisions. Seeding means a rebuild is byte-identical, so CI can check it and test results don't wobble.

## SP-5 Public documents are downloaded, not committed (#4)

**Decision.** Regulator, guidance and principal documents are fetched by `tools/fetch_public.py` with a checksum lock. They're gitignored.

**Why.** Some are copyrighted (principal contractors' documents), so they can't be redistributed. The lock file records which version the hand-checked requirements (#17) were made against. A publisher's update is reported as `CHANGED`, never silently swapped in.

## SP-6 The supplier profile lives outside the pack (#5)

**Decision.** `docs/supplier-profile.md` (people, tickets, sites, numbering) is in `docs/`, not `data/synthetic/`.

**Why.** It's the answer key for consistency, not a document the supplier would hand over. If it were in the pack, ingestion would index it and answer questions from it.

## SP-7 A hand-edit pass to make the pack read like a small business wrote it (#38)

**Decision.** Ten of the pack's source documents were roughened by hand:
- the HSE policy
- the fatigue, journey, drug and alcohol, pre-start and emergency procedures
- the EMP, the hose SWMS, the HSE committee minutes and the toolbox talk records

The edits add an uneven tone, blunt site phrasing ("Fatigue kills", "Do NOT walk for help in the heat"), shorthand in the minutes, a few typos, and two template leftovers: "[insert client D&A policy]" and a trade waste approval marked "TBC". The certificates, insurer documents, spreadsheets, the safety management plans and the org chart were left alone. Real ones are typeset by someone else, or nearly all their text is pinned by Q&A answers or defects.

**Why.** The LLM-drafted pack read too clean to be convincing (the scope doc's risk). Every planted defect's evidence and every Q&A answer's evidence was kept word for word, and the validators prove it: the defect ground truth and `eval/qa.jsonl` came out unchanged.

**The template leftovers are real problems that weren't planted.** The audit found the D&A placeholder (P-010 in the Gate 2 rerun). It shows as a finding no defect explains, which is what a reviewer would want to see. They're kept rather than added to `defects.csv`, because they're there for realism, not to test the checker.

**Effect on the scores.**
- Retrieval: unchanged (hybrid recall@5 0.90, hit@5 0.96).
- Gate 1: 19 / 20.
- All 79 questions: 69, against 68 before.
- Gate 2: missed D12 for a reason unrelated to the edits (#43).

**Revisit** with the HSE reviewer's feedback (#38). A real phone photo could also replace a simulated one (`mess.yaml`).
