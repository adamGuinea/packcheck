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

## EV-11 A question passes only when correct with a right citation (#36)

**Decision.** Answerable: the judge says correct *and* at least one citation points at a source file (and page, for a PDF). Unanswerable: exactly "Not found in this pack." Partial counts as a fail.

**Why.** That's Gate 1's bar: "every answer correct with the right page, all 3 unanswerable declined" (#15). In a compliance tool a half-answer is a risk. "Is the insurance current?" answered "No" without "and there's no renewal in the pack" sends the reader to the wrong next step. Partials are still counted and listed separately, so progress is visible.

**One right citation, not all.** Several questions have two sources holding the same evidence, such as the training matrix and the certificates. Requiring every source would fail answers that are fully supported. The share of sources cited is recorded too.

## EV-12 The judge grades facts strictly, and for now it's the same model (#36)

**Decision.** The judge (the `llm` chat model, Grok 4.7 today) gets the question, the expected answer and the answer. It doesn't see the passages, and replies in a strict schema: verdict, missing facts, wrong statements, reason.

**Why.** Grading against the expected facts only keeps the judge from being swayed by plausible but unsupported detail. The strict schema makes verdicts countable.

**Known weaknesses.**
- **Self-grading.** Grok judges its own answers, and a model can be lenient with itself. A different judge model is planned once another chat deployment exists (#27). Until then, spot-check partials and fails by hand.
- **Strictness depends on the expected answers.** The judge treats every fact in `answer` as required, including context in brackets. The first run showed that's mostly right ("also applies in IVH vehicles", "no renewal in the pack"), but a few may be over-specified ("the Mount Varro A crew"). Review those before Gate 1 rather than loosening the judge.

## EV-13 Every saved run records exactly what produced it (#36)

**Decision.** Results files are named by date, commit and subset. Each one records the git commit (and whether there were uncommitted changes), the check date, and the chat, embedding and judge deployments as configured, plus the model /ask reported. Files are committed and never overwritten.

**Why.** "Every change is scored" only works if every score can be traced to the code and models behind it. A run on uncommitted code is marked `-dirty`. Official runs (gates, model comparisons) should be made on a clean commit.

## EV-14 The runner calls the real API, not the code behind it (#36)

**Decision.** `run_qa.py` sends HTTP requests to a running /ask rather than importing the .NET logic or re-creating it in Python.

**Why.** It scores what a user would get: the same search, prompt, schema and citation checks. Nothing can drift between "what we evaluate" and "what we ship". Questions run 4 at a time, so a 20-question run takes about a minute.

## EV-15 Tune on the failures you can see, judge on the questions you didn't (#15)

**Decision.** When a prompt or setting is changed to fix failing questions, its effect is judged on the questions it wasn't changed for. For Gate 1 that's the other 59 questions, run before and after with `--all`.

**Why.** Fixing the 20 Gate 1 questions while looking at their failures can teach to the test. In #15 the first set of prompt rules took Gate 1 from 13 to 19 but the other 59 from 46 to 44. One rule was helping the gate and hurting everything else. Only the held-out questions showed it. A change that helps the gate but not the rest isn't an improvement.

## EV-16 The hand-made requirement lists are written from the documents, then checked by a person (#17)

**Decision.** `eval/requirements/*.yaml` were drafted by Claude (the coding assistant) reading each principal document's parsed pages directly, not the extractor's output. They're ground truth only once the user has reviewed them, like `qa.yaml`.

**Why.** Recall has to be measured against a list made without looking at what the extractor found, or the extractor's mistakes become the answer key. Drafting from the document itself keeps them independent. It's still a model's reading, though, so a person needs to review it.

**Level of detail.**
- **Queensland Hydro:** one item per question or required document. A question's "also describe how drivers are made aware" part stays in that question's item.
- **MinRes:** what a contractor's documents could show (REQ-9). A process the workers follow is one item. Each training, assessment or certificate, each piece of equipment, and each record kept is an item of its own. Duties that only MinRes's own roles carry, and rules for the day, are left out.

**Considered.** Hand-checking the extractor's output item by item. That's quicker, but it measures precision, not what was missed.

## EV-17 Score extraction with a judge per page, seeing every extracted item and its evidence (#17)

**Decision.** One judge call per page of the hand-made list. Each call carries that page's hand-made items and *every* extracted item (text and evidence), and returns found / partial / missing with the ids of every extracted item that states the requirement or part of it.

**Why.**
- **Every item, not just nearby pages.** An extracted item's page can differ from the hand-made one, and a process item (group isolation) spans several pages. Sending every item costs little: about USD 0.15 for Queensland Hydro and 0.50 for MinRes with grok-4.7.
- **Evidence too.** In the first run the judge saw only each item's text. It marked six Queensland Hydro items partial because the "with records" or "examples" part was in the extractor's evidence list. With evidence included, Queensland Hydro went from 43 to 49 of 50 found.
- **Every match, not just the best.** Asking only for the items it relied on left 33 of 91 MinRes items unmatched, many of them repeats of covered requirements. Asking for every match brought that to 19.

**Limits.**
- Unmatched is still an upper bound: some unmatched MinRes items plainly belong to a hand-made item (the high voltage and radiation ones).
- When grok-4.7 judges grok-4.7's extraction, it's marking its own work (as EV-12). `--judge` picks another model.
- Recall doesn't penalise repeated items: grok-4-20's 64 Queensland Hydro items, some of them duplicates, still found 43 of 50.

## EV-18 Gate 2 judges each planted defect against every finding, and separates "out of scope" (#25)

**Decision.** `eval/gate2.py` makes one judge call per row of `defects.csv`. Each call sees the planted problem (kind, document, what's wrong, expected status) and every finding in the gap report (requirement, status, applies, reason, cited files). The judge says:
- whether any requirement covers what the problem affects (in scope)
- whether a finding identifies it (flagged), and which findings

A defect is then caught, missed or out of scope. A decoy, extraction or expiring row is either a false positive or correctly left. The gate passes with no misses and no false positives. Findings that aren't Met and match no defect are listed for a person to sort into real gaps and mistakes.

**Why.**
- **Meaning, not words.** Whether a finding "identifies" a defect is a question of meaning ("the certificate expired" against D01), and the same document is often cited for something else, so matching files or words isn't enough.
- **Out of scope is a fact about the principal, not the checker.** A requirements-based checker can only flag what the principal asks about, and Queensland Hydro's guide asks nothing about emergency procedures (D14). Counting that as a miss would blame the checker for the principal's questionnaire.
- **Unmatched findings need a person.** They aren't automatically false positives: on Queensland Hydro, 29 of 32 were real gaps the synthetic pack has, because it wasn't written to answer that questionnaire.

**Limits.**
- The in-scope call is the judge's and moved between runs (D15, D17).
- grok-4.7 judges grok-4.7's findings (EV-12).
- The clean pack (`build.py --clean`), indexed separately, would give a proper false-positive baseline. Not built yet.

## EV-19 The expiry register is checked without a model: dates against the pack, defects by file and holder (#19)

**Decision.** `eval/expiry_register.py` makes no model calls. It looks up every item's quote again in the pack's chunks, and checks that the printed date is in the quote. Then, for each dated planted defect (D01, D06, D08, D11, D12, D15, D16, D17), it finds the register items for that defect's file and holder, and checks they all have the expected status. The defect-to-item mapping is written in the script (`EXPECTED`), from each defect's note.

**Why.** "Never state a date that isn't in the document" is a fact about text, so it can be checked exactly, with no judge to trust. Checking the saved register, not just the build's own checks, catches a bug in either. A defect's status at the check date is also exact once the right item is found, and file plus holder finds it without a judge.

**Seen.** 100 of 100 dates in their documents, and 8 of 8 defects right, including D08 (a licence only readable by OCR, current) and D11 (expiring in 59 days).

## EV-20 Gate 2 also counts problems found in the pack; a defect that isn't flagged is missed, in scope or not (#40)

**Decision.** The Gate 2 judge also sees the gap report's pack findings (the document audit and expiry register, GAP-9), each marked with the requirements that used it or as outside the principal's requirements. A defect is caught through a requirement, caught outside the requirements, or missed. "Out of scope" no longer excuses a miss: with the audit, a problem the principal doesn't ask about can still be flagged, as #40 asks. Decoys are checked against the pack findings too.

**Why.** EV-18's "out of scope" was right for a checker that only followed the principal's requirements. With the audit, the pack is checked for problems any principal would care about, and listing them as outside the requirements is part of the result. "In scope" is still reported, so it shows which defects the principal's own document would have caught.
