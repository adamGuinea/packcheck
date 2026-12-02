# Expiry register

Every expiry and due date in the supplier's pack: insurance, licences, training tickets, inspections, calibrations and safety data sheets, with the document and words each date comes from (#19). The API serves it as `GET /expiries`, with each item marked expired, expiring or current at the check date.

Why it's built this way: [DECISIONS.md](DECISIONS.md).

## Running it

It reads the pack's chunks, so ingestion must have run (`uv run python -m ingestion.chunk`).

```bash
uv run python -m expiries
```

```bash
uv run python -m expiries --days 30
```

To apply the renewal rules again to the saved register without new model calls (after the rules change, EXP-7):

```bash
uv run python -m expiries --relink
```

```bash
uv run python eval/expiry_register.py
```

The first builds `data/cache/expiries/register.json`. `--days` sets what "expiring" means when printing (default 60). The API works it out again for whatever window it's asked for. The third checks the register (EV-19).

**Cost and time:** 14 documents, about USD 0.30 and 3 minutes with grok-4.7. The register only needs rebuilding when the pack changes. A different check date or window doesn't need a rebuild.

## How it works

1. **Which documents.** Current (not superseded) documents of the types that carry expiries: insurance and training certificates, licences, registers and inspection reports (EXP-2). Procedures, plans and SWMS only have review dates; the document audit pass checks those (#40).
2. **Read.** The chat model reads one whole document at a time and lists each expiry or due date: what it's for, who or what holds it, its kind, the date, and the exact words it comes from. For a table, that's the whole row and the column heading.
3. **Check every date** (EXP-3). An item is kept only if:
   - its quote is in the document
   - its date is one of the dates printed in the quote
   - for a table row, the date sits in the cell under the column the model named, so a first aid date can't be filed as a working at heights one

   Anything else is dropped and listed under `dropped`, never kept.
4. **One derived date** (EXP-4). A safety data sheet must be reviewed at least every 5 years (WHS Regulation 2011 (Qld) s 330(3)(a)). If a register gives only an SDS's issue date, its review due date is the issue date plus 5 years, marked `derived: true` with the rule. In this pack the chemical register prints its own review dates, so nothing is derived.
5. **Merge repeats** (EXP-5). The same date recorded twice is one item with several `sources`. That means the same kind and due date, and either the same thing in one document, or a matching holder (a shared ID such as `PL-11`, or the same name) in two documents. Examples: the crane certificate and the phone photo of it, or Dan Esposito's licence card and his row in the training matrix. Printed dates win over derived ones, and documents over photos of them.
6. **Status** at the check date: `expired` if the due date has passed, `expiring` if it's within the window, otherwise `current`. An expired item records `replaced_by` when a later, current one exists for the same thing and holder.

## What an item looks like

```json
{
  "what": "First aid HLTAID011",
  "holder": "Josh Albrecht (W03)",
  "kind": "training",
  "date_type": "expires",
  "date": "2026-11-12",
  "due": "2026-11-12",
  "derived": false,
  "status": "expired",
  "replaced_by": null,
  "quote": "W03 | Josh Albrecht | Field Supervisor / hydraulic fitter | Ironbark Creek | … | 12/11/2026 | HR",
  "column": "First aid HLTAID011",
  "file": "Training Matrix 2026 (current).xlsx",
  "sheet": "Matrix",
  "sources": [{ "file": "Training Matrix 2026 (current).xlsx", "page": 1, "sheet": "Matrix" }]
}
```

`kind` is one of insurance, licence, training, certificate, inspection, calibration, sds or other. `date_type` is "expires", "due", or "issued" (an SDS only). `date` is the printed date. `due` is when it lapses: the same date, unless `derived`.

## Results (2026-11-27, check date 1 February 2027)

100 dates from 14 documents: 6 expired, 11 expiring within 60 days, 83 current. None were dropped by the checks. `eval/expiry_register.py`: all 100 dates are in their documents, and all 8 dated planted defects come out right:

| Defect | Item | Status |
| --- | --- | --- |
| D01 | Public and products liability insurance, 18/01/2027 | expired |
| D06 | Craig Mulholland's isolation competency, 04/12/2026 | expired |
| D08 | Dan Esposito's high risk work licence, 14/08/2028 (read from the scan) | current |
| D11 | Motor vehicle and plant insurance, 01/04/2027 | expiring (59 days) |
| D12 | Crane annual inspection, due 20/05/2026 | expired |
| D15 | Gas detector SE-01 calibration, due 12/01/2027 | expired |
| D16 | Josh Albrecht's first aid, 12/11/2026 | expired |
| D17 | Solvent cleaner SDS review, due 15/11/2026 | expired |

The other 10 expiring items are plant servicing and test-and-tag dates from the plant register: real due dates, not planted defects.

## Known limits

- **Holder matching is by ID or name.** Two different people with the same name in two documents would merge if their dates matched too.
- **It doesn't feed the gap matrix yet.** That's the next step for Gate 2 (#25): an expired item should make the matching requirement (training records, insurance, plant inspection) Expired.
