# Document audit

Problems inside the supplier's pack that any principal would care about, whatever its prequalification asks (#40): review dates passed or missing, blank sign-offs, registers with overdue entries, documents the pack refers to but doesn't have, SWMS that contradict their procedures, and expired certificates and tickets. The gap checker (`POST /gaps`, #18) takes these into account for each requirement, and lists the ones no requirement covers as "outside the principal's requirements".

Why it's built this way: [DECISIONS.md](DECISIONS.md).

## Running it

It reads the pack's chunks and the expiry register, so build those first:

```bash
uv run python -m ingestion.chunk
```

```bash
uv run python -m expiries
```

```bash
uv run python -m audit
```

That writes `data/cache/audit/findings.json`. `POST /gaps` reads it the next time it runs. No API restart is needed: the file is read for each gap check.

If only the expiry register changed (for example after `python -m expiries --relink`), redo just the expired-item findings. It makes no model calls and keeps every other finding as it was:

```bash
uv run python -m audit --refresh-expiries
```

**Cost and time:** about USD 1 and 8 to 10 minutes for the pack's 39 current documents and 7 comparisons with grok-4.7. Rebuild it when the pack or the check date changes.

## The five checks

| Check | How | What it finds in this pack |
| --- | --- | --- |
| **Each document on its own** | The model reads each current document whole, and reports review dates passed or missing, blank signatures and sign-ons, register entries the document shows still open past their due date, records kept less often than the document says, and the document contradicting itself (AUD-2) | The emergency procedure past its review date (D14); the unsigned HSE policy (D13); two open, overdue incident actions (D09); the safety plan citing AS/NZS 4801 after saying it moved to ISO 45001 (D03); the heights SWMS with no review date (D04) |
| **Referenced documents missing** | Code only: every document number a document cites is looked for among the pack's own (AUD-3) | The confined space SWMS, IVH-HSE-SWMS-003, listed in the safety plan and the training matrix but not in the pack (D05) |
| **SWMS against their procedures** | The model reads each SWMS or JHA with each procedure it cites, and reports contradictions (AUD-4) | SWMS-002 has the supervisor apply one crew lock, while the isolation procedure says every person applies their own (D07) |
| **Procedures against their records** | The model reads each procedure with the completed records of a form it cites, and reports where the records show it isn't followed: records missing up to the check date, blank sign-offs, faults without follow-up (AUD-6) | The pre-start checklists stop three months before the check date, though the procedure requires them daily (D10) |
| **Expired items** | From the expiry register (#19): expired at the check date, with no current replacement (AUD-5) | Public liability (D01), an isolation competency (D06), the crane inspection (D12), the gas detector calibration (D15), first aid (D16), the solvent SDS (D17) |

Each finding carries a quote, checked against the document. One whose quote isn't found is kept but marked `quote_verified: false`, for a person to check.

## What a finding looks like

```json
{
  "id": "P-007",
  "source": "reference",
  "check": "reference",
  "category": "Safe work method statements",
  "status": "Missing",
  "reason": "IVH-HSE-SWMS-003 is referred to in IVH SMP Rev B FINAL.docx, Training Matrix 2026 (current).xlsx, but no document with that number is in the pack.",
  "file": "IVH SMP Rev B FINAL.docx",
  "document_number": "IVH-HSE-PLN-001",
  "section": "Safety Management Plan > 9 Safe work method statements",
  "quote": "Confined space entry (hydraulic tanks) | …",
  "quote_verified": true,
  "related": [{ "file": "Training Matrix 2026 (current).xlsx", "quote": "…" }]
}
```

| Field | Meaning |
| --- | --- |
| `source` | `document`, `reference`, `comparison` or `expiry`: which check found it |
| `check` | `review`, `signature`, `register`, `contradiction`, `reference`, `expiry` or `other` |
| `category` | The area it affects, from the same list as requirements (REQ-7), so it lines up with requirements and defects |
| `status` | `Partial` (the document has a problem), `Missing` (something it must have isn't there) or `Expired` |
| `related` | For a comparison or a missing reference, the other document involved |

## Known limits

- **One document at a time, apart from cited pairs.** A problem that only shows when two documents are read together is missed unless they're a SWMS and a procedure it cites (AUD-4), or a procedure and the records of a form it cites (AUD-6).
- **Doubtful findings.** A few are arguable: a procedure that forbids removing someone else's lock but also sets out how an abandoned lock is removed with approval is flagged as a contradiction. A person reviews the list.
- **Variation between runs.** Like the other model steps, a rerun can find one or two problems more or fewer.
