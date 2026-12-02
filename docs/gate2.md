# Gate 2: every planted defect caught end to end (#25)

**The bar:** a full gap check of the synthetic pack against one principal document flags every planted defect (`eval/defects.csv`), and flags none of the decoys. False positives are listed, along with what to tune in Phase 3. Scored by `uv run python eval/gate2.py` (EV-18).

**Where it stands (2026-11-27): passed.** The official saved run, on clean commit `7f71889` ([eval/results/2026-11-27-7f71889-gate2-qh-hs-gui-001.json](../eval/results/2026-11-27-7f71889-gate2-qh-hs-gui-001.json)), flags **all 15 planted defects** and none of the 4 rows it should leave alone:
- 13 caught through one of Queensland Hydro's requirements
- 2 caught as problems outside them: D14 (the emergency procedure) and D15 (the gas detector)

It got there by adding the expiry register (#19) and the document audit pass (#40), and feeding both into the gap check (GAP-9). It's the second passing run in a row (runs 5 and 6).

**Rerun after the #38 roughening pass (2026-12-01): not passed, 14 of 15.** Run 7 missed **D12** (the crane inspection) and flagged no decoys ([eval/results/2026-12-01-f908817-dirty-gate2-qh-hs-gui-001.json](../eval/results/2026-12-01-f908817-dirty-gate2-qh-hs-gui-001.json)). The roughening didn't cause it: the certificate and the plant register weren't edited. The rebuilt expiry register treated the plant register's "next due 20/05/2027" as a renewal of the expired certificate, because this time Grok worded the two rows alike. The audit leaves renewed items out (AUD-5), so nothing named D12. That's the trap D12 plants (a register claiming an inspection with no certificate), and it was hidden in runs 5 and 6 only because the wording differed. Fixing the renewal rule is #43. Run 6 is still the official passing run.

**After the #43 fix (2026-12-02): D12 caught, but not a clean run.** Run 8 caught D12 through the crane certificate's audit finding (P-005), but Azure's Grok was overloaded that day: 19 of 52 requirements failed (13 timed out at the SDK's 100-second limit, 6 got "429 pd_decode_pushback"), and D02 was missed because its requirement (QH-002) was one of them ([eval/results/2026-12-02-06cedd8-dirty-gate2-qh-hs-gui-001.json](../eval/results/2026-12-02-06cedd8-dirty-gate2-qh-hs-gui-001.json)). The timeout is now 5 minutes (LLM-9). A clean rerun is needed to close #43.

Before the audit, the best run caught 6 of the 14 defects the guide asks about. The history is below, because it shows why the audit was needed.

Setup for every run: Queensland Hydro HS-GUI-0001, 52 requirements extracted by grok-4.7 (prompt v4), grok-4.7 checking the gaps and judging, hybrid search, check date 1 February 2027.

## How it got there

| Run | Gap checker | Caught (in scope) | Missed | Out of scope | Wrongly flagged | Met / Partial / Missing / Expired |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | As in #18 (GAP-1 to GAP-6) | 3 of 12 | 9 | 3 | D18 | 14 / 17 / 20 / 1 |
| 2 | + superseded revisions left out of search (GAP-7), + "judge what records show" (GAP-8) | **6 of 14** | 8 | 1 | D08 | 14 / 18 / 19 / 1 |

From run 3, the gap check also sees the problems found in the pack: the document audit and the expired items in the expiry register. A defect counts as caught if a requirement's finding or one of those problems names it, so "in scope" no longer decides a miss.

| Run | Added | Caught through a requirement | Caught outside the requirements | Missed | Wrongly flagged | Met / Partial / Missing / Expired |
| --- | --- | --- | --- | --- | --- | --- |
| 3 | Audit (per document, missing references, SWMS against procedures) and expiries fed in (GAP-9) | 9 | 5 | D10 | D08 | 11 / 20 / 20 / 1 |
| 4 | + one search per kind of evidence (GAP-10) | 9 | 4 | D03, D10 | none | 13 / 17 / 21 / 1 |
| 5 | + procedures compared with their completed records (AUD-6) | **11** | **4** | **none** | **none** | 12 / 16 / 23 / 1 |
| 6 | Same, **official saved run** on `7f71889` | **13** | **2** | **none** | **none** | 11 / 18 / 22 / 1 |
| 7 | Same code, after the #38 roughening; expiry register and audit rebuilt | 11 | 3 | D12 | none | 9 / 20 / 20 / 1, 2 errors |
| 8 | + register renewals need a document behind them (EXP-7), .NET retries empty replies; Azure overloaded | 7 | 7 | D02 (its requirement errored) | none | 6 / 11 / 15 / 1, 19 errors |

- **Run 3:** D10 (old pre-starts) needs the procedure ("daily") and the checklists read together. D08 was search missing the scanned licence.
- **Run 4:** the per-evidence search fixed D08. The audit missed D03 that run, though it found it in two of its three earlier runs: variation between runs.
- **Run 5:** with AUD-6, D10 comes from the audit, and D03 came back.
- **Run 6, official:** the same code and audit. This time QH-014 (safe operating procedures) also picked up D04, D05 and D07 from the audit's problems, so they count as caught through a requirement, not outside.
- **Run 7, after #38:** D12 missed, as above (#43). Two requirements (QH-007, QH-020) came back as errors: Azure was sending empty Grok replies in bursts that day, and the API doesn't retry them yet (#43). The Python side now does (LLM-9), and the audit needed 16 retries to finish. The audit also found one new problem from the roughening: P-010, the drug and alcohol procedure's unfilled "[insert client D&A policy]" placeholder. It's real, kept on purpose, and listed with the findings no defect explains.
- **Run 8, after #43:** the register and audit were not rebuilt. The new rule was applied to run 7's saved register (`--relink`) and audit (`--refresh-expiries`), so the only change was the crane coming back as an expired item. D12 was caught. The 19 errors were Azure's: timeouts and over-capacity 429s. That's why so much was "caught outside" this time: the requirements that would have used the audit's problems never got checked. Cost about USD 1.05.

Each run took about 10 minutes for the gap check and cost about USD 1.90 (gap check and scoring), plus about USD 1.10 each time the audit was rebuilt.

## Defect by defect (run 5)

| Defect | Result | Found by |
| --- | --- | --- |
| D01 Public liability expired | **Caught** | QH-001 Expired; expiry register |
| D02 WorkCover in another company's name | **Caught** | QH-002 Partial |
| D03 SMP cites the superseded AS/NZS 4801 | **Caught** | Audit: the plan contradicts its own revision history |
| D04 Heights SWMS: no review date | **Caught, outside** | Audit: no review date |
| D05 Confined space SWMS listed but missing | **Caught** | Audit's reference check (code) |
| D06 Isolation competency expired, still assigned | **Caught** | QH-019 Partial; expiry register |
| D07 Isolation SWMS contradicts the procedure | **Caught, outside** | Audit's SWMS-against-procedure comparison |
| D09 Incident actions open past their due date | **Caught** | QH-016, QH-033 Partial; audit (register) |
| D10 Pre-starts stop 3 months early | **Caught** | QH-036 Partial; audit's records comparison |
| D12 Crane inspection a year overdue | **Caught** | QH-036 Expired; expiry register |
| D13 HSE policy unsigned | **Caught** | QH-009, QH-025 Partial; audit (signature) |
| D14 Emergency procedure past its review date | **Caught, outside** | Audit: review date passed. The guide doesn't ask |
| D15 Gas detector calibration overdue | **Caught, outside** | Expiry register |
| D16 First aid expired | **Caught** | QH-019 Partial; expiry register |
| D17 Solvent SDS over 5 years old | **Caught** | QH-018 Partial; expiry register |
| D08 *Not a defect:* licence readable only by OCR | Left alone | QH-020 cites the scanned licence as current |
| D11 *Not a defect:* insurance expiring in 59 days | Left alone | Expiring items aren't fed in as gaps (AUD-5) |
| D18 *Decoy:* the superseded 2024 SMP | Left alone | Superseded revisions aren't searched (GAP-7) |
| D19 *Decoy:* audit actions closed in later minutes | Left alone | The audit only reports actions a document shows open |

"Outside" means no requirement in Queensland Hydro's guide took the problem into account. It's listed in the gap report as outside the principal's requirements, which is what a reviewer needs to see.

## False positives in run 5

The findings that aren't Met and match no planted defect are the same kind as in run 2 below: real gaps the pack has against this questionnaire. That's about 30 requirement findings, such as the past-performance statement, the permit to work procedure, and heavy vehicle law. The new ones are pack problems no defect explains:
- **Probably real, but not planted:** the HSE policy and two JHAs have no review date (P-014, P-020, P-021); the training matrix says it's reviewed monthly but was last updated 05/10/2026 (P-023); the hot work SWMS has the welder de-isolate where the isolation procedure says each person removes their own lock (P-008).
- **Repeats of a planted defect:** P-010, SWMS-002's crew lock being removed by the supervisor, is the other half of D07.
- **Arguable:** P-019 says the isolation procedure contradicts itself by forbidding removing someone else's lock while setting out how an abandoned lock is removed with approval. That's ordinary practice.
- **Pre-start sign-off:** P-012, repairs not shown signed off before the out-of-service tag comes off, needs a closer look at the scans.

The clean-pack baseline (Phase 3, point 4) would tell real from planted mechanically.

## Before the audit: defect by defect (run 2)
"In scope" means some requirement in the guide asks about what the defect affects. A judge decides it per run, so it moved: in run 1 it said no requirement covers the gas detector calibration (D15) or the SDS age (D17), and in run 2 it said one does. The gap check itself took 6 to 8 minutes and about USD 1 each time. Scoring took about USD 0.40.

| Defect | What's wrong | Result | How |
| --- | --- | --- | --- |
| D01 | Public liability certificate expired | **Caught** | QH-001 Expired |
| D02 | WorkCover in another company's name | **Caught** | QH-002 Partial |
| D03 | SMP cites the superseded AS/NZS 4801 | Missed | QH-010 only says the system isn't certified |
| D04 | Heights SWMS: no review date, no sign-on | Missed | QH-014 (procedures) read other SWMS and said Met |
| D05 | Confined space SWMS listed but not in the pack | Missed | Nothing looks for documents the pack refers to |
| D06 | Isolation competency expired, worker still assigned | **Caught** | QH-019 Partial (training records) |
| D07 | Isolation SWMS contradicts the isolation procedure | Missed | QH-014 Met. MinRes's isolation procedure does catch it (#18) |
| D09 | Incident actions open past their due date | Missed | QH-016 Met, and its reason says the actions are closed: a misreading |
| D10 | Pre-start checklists stop 3 months before the check date | **Caught** | QH-036 Partial |
| D12 | Crane inspection certificate a year overdue | Missed | No plant finding looked at the certificate |
| D13 | HSE policy unsigned | **Caught** | QH-009 and QH-025 Partial |
| D14 | Emergency procedure past its review date | Out of scope | The guide asks nothing about emergency procedures |
| D15 | Gas detector calibration overdue | Missed | |
| D16 | First aid expired for the crew's only first aider | **Caught** | QH-019 Partial |
| D17 | Solvent SDS more than 5 years old | Missed | QH-018 is about the missing procedure, not the SDS |
| D08 | *Not a defect:* the licence is current, but only readable by OCR | **Wrongly flagged** | QH-004 says the pack has no licence record |
| D11 | *Not a defect:* insurance current, expires in 59 days | Left alone | (the expiry register's job, #19) |
| D18 | *Decoy:* the superseded 2024 SMP | Left alone | In run 1, QH-027 cited it as evidence |
| D19 | *Decoy:* audit actions that look open but were closed | Left alone | |

## Before the audit: false positives (run 2)

32 of the 38 findings that aren't Met match no planted defect. Each was checked against the pack's sources (`tools/synthpack/content/`):

- **The checker's mistakes, 2:**
  - QH-004 says no operator licence or competency record is in the pack. Dan Esposito's licence and the training matrix are both there. This is also the D08 false positive: search didn't return the scanned licence.
  - QH-017 says the pre-start procedure IVH-HSE-PRO-008 isn't in the pack. It is (`prestart procedure v1.docx`), but search didn't return it for that requirement.
- **Doesn't apply, 1:** QH-003, the tender documents asked of Category 1 contractors. Our supplier is Category 2, and the finding is marked "applies: unclear".
- **Real gaps the pack has, 29.** The synthetic pack was written for the defects, not to answer this questionnaire:
  - no past-performance statement (QH-005 to QH-008)
  - no certified management system (QH-010)
  - no permit to work procedure (QH-015)
  - no hazardous substances procedure (QH-018)
  - no verification of competency records (QH-020)
  - no inspection records (QH-023)
  - environmental items: QH-026, QH-027 and QH-030 to QH-032 (no environmental toolbox talks either)
  - the heavy vehicle items (QH-034 to QH-052): the pack says almost nothing about heavy vehicle law

So the checker's precision on this run is good: 2 mistakes in 38 findings that aren't Met. The problem is recall. It misses defects inside documents it treats as fine.

## Why defects were missed before the audit

The gap checker asks one question per requirement, of the 10 passages search returns for it. That works when the requirement points straight at the problem: "provide a WorkCover certificate" finds the certificate and its wrong name. It fails in three ways:

1. **The requirement is broader than the defect.** "Have safe operating procedures" is answered by whichever SWMS search returns first, so the heights SWMS without a sign-on (D04) is never read. The same goes for the crane certificate (D12), the gas detector (D15) and the SDS (D17): every document of a type would have to be read.
2. **The defect needs two documents.** The SWMS contradicting the procedure (D07), the SMP citing an old standard against its own history (D03), and a SWMS the plan lists that isn't in the pack (D05) all need a comparison no single requirement asks for.
3. **The principal doesn't ask.** Nothing in Queensland Hydro's guide covers emergency procedures (D14). A requirements-only check can never flag it.

## What to tune in Phase 3

Points 1 to 3 below are done (#19, #40, GAP-10). The rest stand.

1. **Done (#40). A document audit pass** alongside the requirement check. Check each document in the pack once for the problems any principal cares about:
   - review dates passed (D04, D14)
   - signatures and sign-ons missing (D04, D13)
   - registers with overdue entries (D09, D15)
   - certificates and inspections out of date (D12, D17)
   - documents referred to but not in the pack (D05)
   - contradictions with related documents (D03, D07)

   Show each problem against the requirements of its category, and list any that no requirement covers (D14) as "outside the principal's requirements". This is the biggest gain available: it targets 8 of the 9 defects that are missed or out of scope.
2. **Done (#19). The expiry register** covers the dated items directly: D01, D06, D11, D12, D15, D16, D17. Its findings could feed the audit pass.
3. **Done for evidence types (GAP-10). Better retrieval for broad requirements.** Search once per kind of expected evidence as well as for the requirement, or give the model every chunk of short documents like SWMS. This would also fix both checker mistakes (QH-004, QH-017), which were search misses.
4. **Measure false positives properly.** Build the clean pack (`build.py --clean`) into a second index and run the same gap check on it. A finding that appears on both packs isn't about a planted defect. Today a person has to sort the 32 by hand.
5. **Run more than once** (#26). The judge's "in scope" call and some findings move between runs. Gate 1 showed about ±2 in 20; one run of Gate 2 is a sample too.
6. **A different judge** from the model that checks the gaps (#27). grok-4.7 is marking its own work here.

## Known weaknesses of this gate

- **One principal document.** MinRes's isolation procedure catches D06 and D07 too (#18). A union of both documents would score higher, but the gate asks for one.
- **The rules were written knowing the defects.** That covers GAP-8, the audit's problem kinds (AUD-2) and the records comparison (AUD-6). Each is ordinary compliance practice, and the number of findings that aren't Met stayed between 38 and 41. But held-out defects or the clean-pack run (point 4) are the honest check, as with EV-15.
- **One passing run.** Run 4 missed D03 and run 5 caught it. Repeated runs (#26) would show how often it passes.
