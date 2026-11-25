# Evaluation decisions

Why the test data and scoring work the way they do. Add a new entry rather than rewriting an old one; mark reversed ones **Replaced by EV-n**.

## EV-1 Score everything against fixed, versioned test data (#7, #9)

**Decision.** The pack has known planted defects (`defects.csv`) and a golden Q&A set (`qa.jsonl`). Every change to chunking, search, prompts or models is scored against them.

**Why.** RAG systems fail quietly: an answer can sound right and cite the wrong page. Without fixed test data, "it seems better" is the only measure. With it, each change moves a number, and model comparisons (#27) are fair.

## EV-2 One fixed check date: 1 February 2027 (#7)

**Decision.** Every expected answer is "as of" 2027-02-01. It's set in `register.yaml` and `defects.yaml`, and the build refuses to run if they disagree. `.env.example` carries it as `PACKCHECK_CHECK_DATE`.

**Why.** Expired versus Met depends on the day you ask. A moving "today" would change the right answers over time.

## EV-3 Hand-written YAML is the source; CSV and JSONL are generated (#7, #9)

**Decision.** People edit `tools/synthpack/defects.yaml` and `eval/qa.yaml`. Scripts generate `defects.csv` and `qa.jsonl`, and CI fails if the generated files are out of date.

**Why.** YAML is easy to write and review. The generated files are easy for code to read. The generator validates as it goes, so a typo can't sneak into the ground truth.

## EV-4 Evidence strings are checked against the built pack (#9)

**Decision.** `build_qa.py` refuses to write `qa.jsonl` unless every evidence string really appears in its source file. For an unanswerable question, every `absent` term must appear nowhere in the pack. Page numbers for PDFs are worked out from where the evidence is.

**Why.** A test set with a wrong expected answer quietly punishes a correct system. Checking against the real files catches that at build time.

**Scans.** Image-only PDFs have no text to check, so they're checked against the same document rendered digitally (what a perfect OCR pass would read), and their sources are marked `"ocr": true`.

## EV-5 A fixed Gate 1 subset: 20 questions, 3 unanswerable (#9, #15)

**Decision.** `gate1: true` marks the same 20 questions every time.

**Why.** A gate has to mean the same thing on every run. Picking questions at random would let the pass mark drift. The 3 unanswerable ones test that the system says "not found" instead of making something up.

## EV-6 Measure retrieval separately from answers (#12)

**Decision.** `retrieval.py` scores search alone with recall@5 and hit@5, before any model is called.

**Why.** If an answer is wrong, you need to know whether search missed the passage or the model misread it. The fixes are completely different (chunking and search, versus prompts and models). It also lets search improve while models are blocked (#39).

**Why 5.** /ask is expected to put about 5 chunks in the prompt (#14). If the evidence isn't in the top 5, the model never sees it.

## EV-7 A copy or a photo of the right file counts as right (#9, #12)

**Decision.** Retrieval accepts a chunk from the cited file, a byte-identical copy, or a phone photo of it.

**Why.** All three hold the same evidence. Citing `IMG_20251114_162212.jpg` instead of `First aid certs - all.pdf` is a correct citation. Duplicates are never the *only* source of an answer, so this can't hide a real miss.

## EV-8 Answers will be scored by an LLM judge against the expected facts (#9, #36)

**Decision.** `answer` in `qa.jsonl` holds the facts a correct answer must contain. A language model compares each answer against it. Pages are compared exactly.

**Why.** Correct answers can be worded many ways, so exact string matching would fail good answers. A judge model checking "does it state these facts" is the usual approach. The judge's own accuracy should be spot-checked by hand.

**Status.** Planned; the runner is #36.

## EV-9 A clean pack for false positives (#7)

**Decision.** `build.py --clean` builds the same pack with no defects into `data/cache/clean-pack/`.

**Why.** A gap checker that flags everything would "catch" every defect. Running it on the clean pack should flag nothing, which measures false positives. The two decoys (kind `decoy`) test the same thing inside the seeded pack.

## EV-10 Treat differences under about 0.03 as noise (#12, #14)

**Decision.** A change to search or chunking counts as an improvement only if it moves recall@5 by more than about 0.03 (two questions out of 69), or holds up on a rerun.

**Why.** The same hybrid search gave recall@5 0.88 on one run and 0.90 on the next two, with nothing changed. Approximate vector search and tied scores can reorder results between runs. One question is worth about 0.015, so a one- or two-question swing means nothing on its own.
