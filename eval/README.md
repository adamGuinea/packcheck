# Evaluation

Test data and results for PackCheck. Every change to chunking, prompts or models is scored against the files here.

## Check date

**All expected answers are as of 1 February 2027.** The check date is the "as of" date for a compliance check: a certificate is Met or Expired depending on the day you ask. It is fixed so that the expected answers never drift, and it lines up with the pack's story (the HSE minutes set a 12 February 2027 deadline for the Queensland Hydro prequalification pack).

The check date is set in `tools/synthpack/register.yaml` and `tools/synthpack/defects.yaml`, and the build refuses to run if they disagree.

## defects.csv

The seeded defects in the synthetic pack (`data/synthetic/`), and the expected result for each. **Generated** by `tools/synthpack/build.py` from `tools/synthpack/defects.yaml`. Edit the YAML, never the CSV.

| Column | Meaning |
| --- | --- |
| `id` | D01, D02, ... |
| `kind` | `defect`: a gap the gap matrix must flag. `expiring`: current, but must appear in the expiry register. `extraction`: current, but the evidence is hard to read (tests OCR). `decoy`: looks like a gap but isn't; flagging it is a false positive. |
| `document_number`, `title`, `file` | The document in the pack. A `Missing` defect names the document that should be there. |
| `page` | Page of the evidence, for PDFs. Blank for Word and Excel files, whose page numbers depend on how they are rendered, and for defects that are an absence. Fill these in once ingestion (#10) settles page numbers. |
| `location` | Where in the document, in words: section, sheet and row. |
| `area` | The kind of requirement affected, to map onto a principal's requirements once they are extracted (#16, #17). |
| `expected_status` | Met, Partial, Missing or Expired, as of the check date. |
| `evidence` | Text on the page that proves it, where there is some. |
| `note` | What is wrong, in one line. |
| `planted_by` | The issue that plants it. D08 is planted by #8 (scanning). |

### What's in it

| Kind | Count | Expected statuses |
| --- | --- | --- |
| defect | 15 | 6 Expired, 8 Partial, 1 Missing |
| expiring | 1 | Met, and flagged in the expiry register |
| extraction | 1 | Met, read from a scan |
| decoy | 2 | Met, and must not be flagged |

Several defects need more than one document to spot. For example, D07 (the isolation SWMS contradicts the isolation procedure), D12 (the plant register claims a crane inspection that has no certificate) and D19 (audit actions look open until you read the committee minutes).

### Clean baseline

`build.py --clean` builds the same pack with no defects into `data/cache/clean-pack/` (not committed). A gap check on it should flag none of the seeded defects, which gives a false-positive baseline.

## Still to come

- `qa.jsonl`: the golden question set (#9)
- `requirements/`: hand-checked requirements from the two principal documents (#17)
- `results/`: scored runs, one per commit and model configuration (#26, #36)
