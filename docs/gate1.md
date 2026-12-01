# Gate 1: Q&A cites the right page (#15)

**The bar:** the 20 fixed Gate 1 questions (17 answerable, 3 unanswerable) each answered correctly with a right citation, and the 3 unanswerable ones declined. Scored by `uv run python eval/run_qa.py --gate1` (#36).

**Where it stands (2026-11-26):** the official saved run, on clean commit `6c07315`, scored **19 / 20** ([eval/results/2026-11-26-6c07315-gate1.json](../eval/results/2026-11-26-6c07315-gate1.json)). The one miss was Q020, a partial: the answer gave "within 24 hours" but left out reporting to the supervisor before the end of the shift. Q020 passed in runs 3 and 4 on the same kind of prompt, so this is the run-to-run spread, not a new fault. The right section was retrieved (passage 3), and every citation was right (17 / 17). Rerunning until it passes would be picking the best result, so the saved run stands as it is.

Setup for every run below: hybrid search, 8 passages, Grok 4.7 answering and judging (`grok-4.7`), Cohere `embed-v-4-0` embeddings, check date 1 February 2027.

## How it got there

| Run | Prompt | Gate 1 (20) | The other 59 | All 79 |
| --- | --- | --- | --- | --- |
| 1 | After #14 ("concise but complete") | 11 | not run | not run |
| 2 | Same prompt, all questions | 13 | 46 | 59 |
| 3 | + conditions, every value, registers, what's missing, "no extra details" | 19 | 44 | 63 |
| 4 | Run 3 without "no extra details" | **20** | **48** | **68** |
| 5 | Run 4's prompt, committed (`6c07315`), **official saved run** | **19** | not run | not run |
| 6 | Same prompt, after the #38 roughening pass (pack re-parsed and re-indexed) | 19 | 50 | 69 |

Runs 1 and 2 used the same prompt and scored 11 and 13 on Gate 1; runs 4 and 5 used the same prompt and scored 20 and 19. Run 6 checked that roughening the pack's wording (#38) didn't break anything: the one Gate 1 miss was Q002 (insurance, a document that wasn't edited), and the full set scored one more than run 4. The only failure not seen before was Q055, a partial: the right date and citation, but without "about three months before the check date" or "required daily". The pre-start procedure was roughened, but its "Daily pre-start" heading wasn't touched, so this looks like run-to-run spread. Results: `eval/results/2026-11-30-f908817-dirty-all.json`. **Expect about ±2 between runs** (EV-10): Grok and the judge aren't deterministic, and borderline answers flip (Q035 passed in one run and was partial in another).

**Checking for teaching to the test.** The prompt was changed while looking at Gate 1 failures, so the other 59 questions are the honest check (EV-15). Run 3 fixed 6 Gate 1 questions but didn't help the rest (44 against 46). Its "no extra details" rule cost Q008 the issue date it needed. With that rule removed (run 4), the other 59 went to 48, so the remaining changes help in general, if only a little.

## What changed in the prompt

General rules, not ones aimed at particular questions (ASK-9):

- Give a rule with its conditions: who and where it applies to, when (before, during, after), any extra requirement, and exceptions.
- When a passage gives several values for what's asked (separate limits on one policy, several licence classes), give them all.
- For a register or list, give each matching entry with its details: what happened, where, the owner and the due date.
- When something is expired, overdue or missing, say whether a renewal appears and whether the person or item is still assigned. Say so if no renewal appears.

## What failed and why

The Gate 1 failures before the fix were all **partial** answers: right, but missing a fact the expected answer lists. Nothing was wrong, and every citation was right.

| Kind | Questions | Cause | Fixed by |
| --- | --- | --- | --- |
| A rule given without its scope or conditions | Q014 ("and in IVH vehicles"), Q020 (report to the supervisor first), Q023 ("during the job"), Q026 (under a rescue plan) | The model gave the headline fact and dropped the rest | The conditions rule, mostly: Q020 slipped again in run 5 |
| Only one of several values | Q002 (products liability limit) | Answered "public liability" literally | The every-value rule |
| A register entry without its details | Q062 (40 L, EX-04, the lock removed) | Listed the entries, not what they were | The register rule |
| Needs a second fact about status | Q040 (still assigned to isolation work), Q048 (no renewal in the pack) | Stopped at "expired" | The what's-missing rule |
| Possibly over-specified | Q035 ("the Mount Varro A crew") | The answer named the right five people and date; the question doesn't ask which crew | Flaky: passes on some runs. Left as is; the expected answer is ground truth |

## What the full set shows for Phase 2

Across all 79 questions (run 4), 11 still fail. They matter more than Gate 1, because most of them are the planted defects (`eval/defects.csv`):

- **The pack contradicts itself or is missing something, and /ask takes the documents at their word.** These are the gap checker's job (#18), not something a prompt can fix:
  - Q051: the plant register claims a crane inspection that has no certificate.
  - Q060: the safety plan's references cite AS/NZS 4801 but its history says ISO 45001.
  - Q061: a confined space SWMS is listed and assigned, but isn't in the pack.
  - Q066 (in earlier runs): the HSE policy's signature block is blank, but /ask said it was signed.
- **Search didn't find the evidence:** Q039 ("forklift": the matrix says "LF") and Q065 ("which SWMS is missing a sign-on?" needs every SWMS, not the top 8). The first is a vector-search miss that comes and goes. The second needs a different approach: check every document of a type, which is what the gap checker does.
- **Partial, a detail short:** Q007, Q042, Q043, Q050, Q063, Q069. Some are cross-document ("not on the 2025 first aid certificates"), and some are identifiers the expected answer includes (serial numbers).

**Unanswerable questions:** all 10 declined, in every run.

**Quotes:** 1 unverified in 79 (Q018, a passing answer). The quote check works as a tripwire.

## Known weaknesses of this gate

- **Grok judges its own answers** (EV-12). A different judge model is planned once another chat deployment exists (#27).
- **One run is a sample, not a measurement.** A 20 / 20 can be a 19 / 20 on the next run. #26 should run each question several times and report the spread.
- **The prompt was tuned with the gate questions in view.** The other 59 questions are the check, and they improved only slightly.
