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
