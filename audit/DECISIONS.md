# Document audit decisions

Why the document audit pass works the way it does. Each entry says what was decided, why, what else was considered, and when to revisit it. Add a new entry rather than rewriting an old one. If a decision is reversed, mark the old one **Replaced by AUD-n**.

## AUD-1 Check the pack's documents themselves, once, whatever the principal asks (#40)

**Decision.** A Python step (`uv run python -m audit`) builds one list of problems found in the pack, from four sources:
- each document on its own
- referenced documents that are missing
- each SWMS or JHA against the procedures it cites
- expired items in the expiry register

The gap checker gives that list to the model for every requirement (GAP-9).

**Why.** Gate 2 (#25) showed the gap checker misses problems inside documents it accepts. It answers each requirement from the top 10 search passages, so a SWMS without a review date, an incident register with overdue actions, or a SWMS contradicting a procedure are never read for what they are. These problems matter to any principal, so they're found once per pack, not once per requirement. A problem no requirement asks about (D14, an emergency procedure past its review date) can still be shown, as "outside the principal's requirements".

**Considered.**
- More passages or more searches per requirement. That costs more on every requirement, still doesn't read every document, and can't find a document that isn't there.
- A fixed checklist of rules in code, such as "every SWMS has a review date". That's good for what can be read reliably from structure, and it's how references are checked (AUD-3). But reviews, signatures and registers are worded too many ways.

## AUD-2 One model call per document, for a short list of problem kinds (#40)

**Decision.** Each current document is read whole by the chat model, which reports only:
- review dates passed or missing
- blank signatures and sign-ons
- register entries the document itself shows open past their due date
- the document contradicting itself, or citing a standard it says it has replaced
- other problems an assessor would reject it for

It's told not to report:
- expiry dates (the expiry register covers those)
- actions whose status the document doesn't show
- the demo pack's "SAMPLE" markings

Each finding needs a quote. A quote that isn't found is kept but flagged (`quote_verified: false`), as with extracted requirements (REQ-6).

**Why.**
- **A short list keeps it to what an assessor rejects a document for**, and gives findings that can be checked.
- **Actions whose status the document doesn't show.** Without that rule, the August audit report's three actions (the D19 decoy) would be flagged as open, but they were closed in the November minutes.
- **The SAMPLE rule.** The first run flagged the WorkCover certificate and the first aid certificates as "not real" because of the demo pack's sample markings. Telling the model to ignore them removed both, without losing any planted defect.

**Cost.** About USD 1 a build (39 documents and 7 comparisons, about 150,000 output tokens), and 8 to 10 minutes.

## AUD-3 Missing documents are found by code: every cited number looked for in the pack (#40)

**Decision.** Every document number of the form `IVH-XXX-XXX-NNN` that a current document cites is looked up among the pack's own document numbers. A missing one becomes one finding, citing each place it's referred to.

**Why.** "Is this document in the pack?" is a lookup, not a judgement, so no model is needed and it can't be wrong in the way a model can. It finds D05: the confined space SWMS (IVH-HSE-SWMS-003), listed in the safety plan and the training matrix but not in the pack. It's the only missing number.

**Limit.** It only knows this supplier's numbering pattern. Another supplier's pack would need its pattern set, or the pattern learned from the pack's own document numbers.

## AUD-4 Compare each SWMS or JHA with the procedures it cites (#40)

**Decision.** For every SWMS or JHA that cites a procedure in the pack, the model reads both whole and reports where the SWMS's steps contradict what the procedure requires. There are 7 such pairs in the pack.

**Why.** D07 (SWMS-002 has the supervisor apply one crew lock, while the isolation procedure says every person applies their own) is only visible with both documents side by side. Citations decide which pairs to compare: a SWMS that cites a procedure is meant to follow it. Comparing every pair of documents would be over 700 calls.

**Limit.** A contradiction between documents that don't cite each other isn't looked for.

## AUD-5 Expired items from the expiry register join the list (#40)

**Decision.** Every expiry register item that's expired at the check date, with no current replacement, becomes a finding with status Expired and a category from its kind (insurance, licence, training, first aid, inspection, calibration, SDS). Expiring items (still current) don't.

**#43:** an item that only a register claims was renewed stays expired, and the finding says which register claims it (EXP-7).

**Why.** The register already checks each date against its document (EXP-3), so the gap checker can rely on it. One list keeps the gap check's prompt to one section. Expiring items aren't gaps at the check date: D11 (insurance expiring in 59 days) must not make a requirement fail.

## AUD-6 Compare each procedure with the completed records it requires (#40)

**Decision.** For every procedure that cites a form whose completed records are in the pack (`doc_type` "record"), the model reads both and reports where the records show the procedure isn't being followed:
- records missing for a period the procedure requires them, up to the check date
- required fields or sign-offs left blank
- faults recorded without the follow-up the procedure requires

In this pack that's one pair: the pre-start procedure (IVH-HSE-PRO-008) and the scanned pre-start checklists (IVH-HSE-FRM-002).

**Why.** D10 (the latest pre-start checklists are three months before the check date, though pre-starts are daily) needs both documents. The checklists don't say they're daily; only the procedure does. A rule added to the single-document audit ("records kept less often than the document says") didn't catch it, because the single document never says how often. The gap checker caught D10 in one Gate 2 run out of four, when search happened to return both. Pairing by citation, as for SWMS (AUD-4), makes it a deliberate check.
