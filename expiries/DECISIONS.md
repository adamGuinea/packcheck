# Expiry register decisions

Why the expiry register works the way it does. Each entry says what was decided, why, what else was considered, and when to revisit it. Add a new entry rather than rewriting an old one. If a decision is reversed, mark the old one **Replaced by EXP-n**.

## EXP-1 Built once by a Python step; the API works out the status (#19)

**Decision.** `uv run python -m expiries` reads the pack and writes `data/cache/expiries/register.json`. `GET /expiries` reads that file and works out each item's status against the check date and the window it's asked for.

**Why.** Finding the dates needs the model and costs money, but only changes when the pack changes. Working out the status is date arithmetic, and the web app will want different windows ("next 30 days") and the check date may change. Splitting the two means neither needs a rebuild. It's the same split as requirement extraction (REQ-1): Python for the offline model work that reuses ingestion's output, .NET for serving.

**Revisit when** the pack can be uploaded through the app. The build would then run after ingestion, in the same pipeline.

## EXP-2 Only documents of the types that carry expiries (#19)

**Decision.** The build reads current documents whose `doc_type` is an insurance certificate, training certificate, licence, register, inspection report or certificate. Superseded revisions are skipped.

**Why.** Those are the documents with expiry and due dates. Procedures, plans and SWMS only carry review dates, which are the document audit pass's job (#40), and reading them would cost calls for nothing. Superseded revisions can't make anything current or expired today.

**Trade-off.** If ingestion gives a document the wrong type, its dates are missed. The 14 documents read include every file a dated planted defect is in.

## EXP-3 The register never states a date that isn't in the document (#19)

**Decision.** Every item must carry a quote. The code keeps it only if:
- the quote is in the document
- the date is one of the dates printed in the quote, using ingestion's Australian day/month/year date reader
- for a table row, the date sits in the cell under the column heading the model named, with the header found in the same chunk

Items that fail are dropped and listed, never kept. `eval/expiry_register.py` checks the saved register again on its own.

**Why.** It's #19's hardest requirement. A model can misread or invent a date. Quotes can be checked, and the date-in-quote check catches a date typed wrong. The column check matters for the training matrix, where one row holds eight different tickets' dates: without it, a first aid date could be recorded as working at heights and still pass the other two checks.

**Seen.** In the first build, nothing was dropped from 114 items.

## EXP-4 One derived date: a safety data sheet's review, issue date plus 5 years (#19)

**Decision.** When a register gives an SDS's issue date, the item's due date is the issue date plus 5 years, marked `derived: true` with the rule (WHS Regulation 2011 (Qld) s 330(3)(a): the manufacturer must review the SDS at least once every 5 years). When the register prints its own review date, that printed date is used and the derived one is merged away.

**Why.** An SDS doesn't "expire", but one more than 5 years old shouldn't be relied on (D17). This is the only rule-based date, and it's marked as such, so the register still never presents a worked-out date as printed. In this pack the chemical register prints a review-due column, so no derived dates survive. The rule stays for packs that don't.

## EXP-5 Merge the same date recorded twice; mark expired items that have been renewed (#19)

**Decision.**
- **Merging.** Two items are one when they have the same kind and due date, and either the same thing and holder in one document, or a matching holder in two documents (a shared ID such as `PL-11` or `W12`, or the same name without the IDs). The merged item lists every source. Printed dates win over derived ones, and documents over photos of them.
- **Renewals.** An expired item gets `replaced_by` when a later, current item exists for the same thing and holder.

**Why.**
- **Repeats are common.** The pack has photos of certificates and licences that also appear on the training matrix. Listing each twice would double-count expiries.
- **The thing must match too, within one document.** A training matrix row often has two tickets with the same date (confined space and gas test, both 29/08/2027), and those must stay separate.
- **Renewals.** An expired ticket with a current replacement isn't a gap. A person still sees both.

**Seen.** 114 items became 100: twelve SDS printed-and-derived pairs, the crane certificate and its photo, and Dan Esposito's licence card and matrix row. Each merge was checked by hand.

**Trade-off.** Two different people with the same name and the same date in two documents would merge. That's unlikely in a supplier's pack, and both sources would still be listed.

## EXP-6 The check date can be chosen for each request (#37)

**Decision.** `GET /expiries` takes an optional `checkDate` (yyyy-MM-dd, 2000 to 2100) and gives each item `daysLeft`: the days from the check date to the due date, negative once it has passed. Without it, the configured check date is used, as before.

**Why.**
- **The register doesn't depend on the date.** Statuses were always worked out by the API (EXP-1), so "what will have lapsed by the tender closing date?" costs nothing and needs no rebuild.
- **Renewals follow the date too.** A renewal only counts if it's still in date at the chosen check date.
- **`daysLeft` from the API:** the web app can filter by 30, 60 or 90 days without doing date arithmetic in the browser's time zone.

**Note.** The gap checker and /ask still use the configured check date. Only the expiries screen lets it be changed.

## EXP-7 A register's date alone doesn't renew an expired certificate (#43)

**Decision.**
- **The rule.** An expired item only counts as renewed (`replaced_by`) if the later date comes from a document at least as strong as the one that shows it expired. A register or matrix (`doc_type` "register") can renew another register entry. It can't renew something a certificate, licence or report shows as expired.
- **What happens instead.** When only a register gives the later date, the item stays expired, and `claimed_by` records the register and its date. The audit's finding names it: "plant register.xlsx gives a later date (20/05/2027), but no newer certificate, licence or report in the pack backs it up."
- **No-cost reruns.** `python -m expiries --relink` applies the rule again to the saved register without model calls, and `python -m audit --refresh-expiries` redoes only the audit's expired-item findings.

**Why.**
- **What a register is.** It's the supplier's own record of what it believes, not evidence. D12 plants exactly this: the plant register says the crane was inspected on 20/05/2026, and no certificate backs it up.
- **The old rule depended on wording.** It hid D12 whenever Grok worded the certificate's row and the register's row alike. That happened in the Gate 2 rerun after #38, but not in runs 5 and 6, so the weakness went unnoticed.
- **The check now catches it.** `eval/expiry_register.py` fails a planted expiry that's marked renewed. Run on that register, it flags D12.

**The trade-off.** A training ticket renewed on the matrix but missing its new certificate now shows as expired, with the claim noted. A principal would ask for the certificate anyway. The original EXP-5 test (an expired certificate renewed by the matrix) was changed to use a newer certificate.

**Alternatives.**
- Comparing the register's "last done" date with the certificates would be closer to how a person checks, but it needs more extraction.
- Trusting registers and flagging the gap elsewhere is how D12 was missed.

**Revisit** if a pack's registers are themselves the evidence (some principals accept a signed training matrix), or if the API should show `claimed_by` on the expiries screen (today it shows only as Expired).
