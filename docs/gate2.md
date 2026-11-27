# Gate 2: every planted defect caught end to end (#25)

**The bar:** a full gap check of the synthetic pack against one principal document flags every planted defect (`eval/defects.csv`), and flags none of the decoys. False positives are listed, along with what to tune in Phase 3. Scored by `uv run python eval/gate2.py` (EV-18).

**Where it stands (2026-11-27): not passed.** Against Queensland Hydro's prequalification guide, the gap checker catches **6 of the 14 defects that the guide asks about**, and flags 1 of the 4 rows it should leave alone. These figures are from unsaved runs. **Plan (agreed 2026-11-27):** keep #25 open. Build the expiry register (#19) and the document audit pass (#40), feed both into the gap matrix, then do the official saved run.

Setup for every run: Queensland Hydro HS-GUI-0001, 52 requirements extracted by grok-4.7 (prompt v4), grok-4.7 checking the gaps and judging, hybrid search, check date 1 February 2027.

## How it got there

| Run | Gap checker | Caught (in scope) | Missed | Out of scope | Wrongly flagged | Met / Partial / Missing / Expired |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | As in #18 (GAP-1 to GAP-6) | 3 of 12 | 9 | 3 | D18 | 14 / 17 / 20 / 1 |
| 2 | + superseded revisions left out of search (GAP-7), + "judge what records show" (GAP-8) | **6 of 14** | 8 | 1 | D08 | 14 / 18 / 19 / 1 |

"In scope" means some requirement in the guide asks about what the defect affects. A judge decides it per run, so it moved: in run 1 it said no requirement covers the gas detector calibration (D15) or the SDS age (D17), and in run 2 it said one does. The gap check itself took 6 to 8 minutes and about USD 1 each time. Scoring took about USD 0.40.

## Defect by defect (run 2)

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

## False positives: findings that match no planted defect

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

## Why defects are missed

The gap checker asks one question per requirement, of the 10 passages search returns for it. That works when the requirement points straight at the problem: "provide a WorkCover certificate" finds the certificate and its wrong name. It fails in three ways:

1. **The requirement is broader than the defect.** "Have safe operating procedures" is answered by whichever SWMS search returns first, so the heights SWMS without a sign-on (D04) is never read. The same goes for the crane certificate (D12), the gas detector (D15) and the SDS (D17): every document of a type would have to be read.
2. **The defect needs two documents.** The SWMS contradicting the procedure (D07), the SMP citing an old standard against its own history (D03), and a SWMS the plan lists that isn't in the pack (D05) all need a comparison no single requirement asks for.
3. **The principal doesn't ask.** Nothing in Queensland Hydro's guide covers emergency procedures (D14). A requirements-only check can never flag it.

## What to tune in Phase 3

1. **Add a document audit pass** alongside the requirement check. Check each document in the pack once for the problems any principal cares about:
   - review dates passed (D04, D14)
   - signatures and sign-ons missing (D04, D13)
   - registers with overdue entries (D09, D15)
   - certificates and inspections out of date (D12, D17)
   - documents referred to but not in the pack (D05)
   - contradictions with related documents (D03, D07)

   Show each problem against the requirements of its category, and list any that no requirement covers (D14) as "outside the principal's requirements". This is the biggest gain available: it targets 8 of the 9 defects that are missed or out of scope.
2. **The expiry register (#19)** covers the dated items directly: D01, D06, D11, D12, D15, D16, D17. Its findings could feed the audit pass.
3. **Better retrieval for broad requirements.** Search once per kind of expected evidence as well as for the requirement, or give the model every chunk of short documents like SWMS. This would also fix both checker mistakes (QH-004, QH-017), which were search misses.
4. **Measure false positives properly.** Build the clean pack (`build.py --clean`) into a second index and run the same gap check on it. A finding that appears on both packs isn't about a planted defect. Today a person has to sort the 32 by hand.
5. **Run more than once** (#26). The judge's "in scope" call and some findings move between runs. Gate 1 showed about ±2 in 20; one run of Gate 2 is a sample too.
6. **A different judge** from the model that checks the gaps (#27). grok-4.7 is marking its own work here.

## Known weaknesses of this gate

- **One principal document.** MinRes's isolation procedure catches D06 and D07 too (#18). A union of both documents would score higher, but the gate asks for one.
- **The prompt rule in run 2 was written knowing the defects** ("judge what records show"). It's general compliance practice, and the number of findings that aren't Met didn't move (38 in both runs), but held-out defects or the clean-pack run (point 4) are the honest check, as with EV-15.
