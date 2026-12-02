"""Build the expiry register (#19): every expiry or due date on the pack's certificates, licences, tickets and
registers.

    uv run python -m expiries                 # build data/cache/expiries/register.json
    uv run python -m expiries --days 30       # "expiring" means within 30 days of the check date (default 60)
    uv run python -m expiries --relink        # apply the renewal rules again to the saved register (no model calls)

Reads the pack's chunks (data/cache/chunks.jsonl, from ingestion), one document at a
time, for the document types that carry expiries (EXP-2). The chat model lists
each date with the exact words it comes from. The code then checks, for every
item (EXP-3):

- the quote is in the document, and the date is in the quote;
- for a table row, the date sits under the column the model names.

An item that fails is dropped and listed, never kept: the register never states a
date that isn't in the document. The one derived date is a safety data sheet's
review due date, its issue date plus 5 years (WHS Regulation 2011 (Qld) s 330(3)(a)),
marked as derived (EXP-4).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ingestion.chunk import CHUNKS_PATH, find_dates
from ingestion.config import ROOT, SettingsError
from ingestion.parse import flat

OUT = ROOT / "data" / "cache" / "expiries" / "register.json"
PROMPT_VERSION = 1
DEFAULT_DAYS = 60
EXPIRED = "expired"
WORKERS = 4

# Document types (from ingestion's doc_type) that carry expiry or due dates. Procedures, plans and SWMS only have
# review dates, which the document audit pass checks (#40).
DOC_TYPES = {"insurance certificate", "training certificate", "licence", "register", "inspection report", "certificate"}

KINDS = ["insurance", "licence", "training", "certificate", "inspection", "calibration", "sds", "other"]
DATE_TYPES = ["expires", "due", "issued"]
SDS_REVIEW_YEARS = 5
# A register or matrix only states a date. It can't renew something a certificate, licence or report shows as expired
# without a newer document behind it (#43): that's how the plant register hides the overdue crane inspection (D12).
REGISTERS = {"register"}
PHOTOS = {".jpg", ".jpeg", ".png", ".heic"}
SDS_RULE = "A safety data sheet must be reviewed at least once every 5 years (WHS Regulation 2011 (Qld) s 330(3)(a))."

SYSTEM = """You list the expiry and due dates in one document from a supplier's compliance pack: insurance certificates,
licences, training tickets, certificates, inspection and calibration records, and safety data sheets.

For each date, give one item:
- what: the thing that expires or falls due, as the document names it ("Public and products liability insurance",
  "First aid HLTAID011", "Annual crane inspection", "Calibration").
- holder: who or what it belongs to: a person (with their ID if the document gives one), a plant item or vehicle (with
  its ID), or the company.
- kind: insurance, licence, training, certificate, inspection, calibration, sds or other.
- date_type: "expires" for an expiry date or the end of a period of cover; "due" for when the next inspection,
  calibration, refresher or test is due; "issued" only for a safety data sheet's issue or revision date.
- date: the date as YYYY-MM-DD. Dates in the document are Australian: day/month/year.
- quote: the exact words the date comes from, copied character for character: the sentence, or for a table the whole
  row exactly as written.
- column: for a table, the column heading the date sits under, exactly as written. Empty otherwise.

Rules:
- Only dates that are printed in the document. Never work a date out, and never guess one that isn't there.
- Skip dates that aren't expiries or due dates: issue dates (except a safety data sheet's), dates of birth, dates work
  was done, document review dates, meeting dates, and corrective action due dates.
- A table with a date for each person or item gives one item per date.
- If the document has none, return an empty list."""

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "what": {"type": "string"},
                    "holder": {"type": "string"},
                    "kind": {"type": "string", "enum": KINDS},
                    "date_type": {"type": "string", "enum": DATE_TYPES},
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                    "quote": {"type": "string"},
                    "column": {"type": "string"},
                },
                "required": ["what", "holder", "kind", "date_type", "date", "quote", "column"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


def load_documents(path: Path = CHUNKS_PATH) -> dict[str, list[dict]]:
    """Chunks by file, for current documents of the types that carry expiries."""
    docs: dict[str, list[dict]] = {}
    for line in path.read_text().splitlines():
        c = json.loads(line)
        if c.get("doc_type") in DOC_TYPES and not c.get("superseded"):
            docs.setdefault(c["file"], []).append(c)
    return docs


def where(chunk: dict) -> str:
    parts = []
    if chunk.get("page"):
        parts.append(f"page {chunk['page']}")
    if chunk.get("sheet"):
        parts.append(f"sheet {chunk['sheet']}")
    return ", ".join(parts) or "document"


def user_message(file: str, chunks: list[dict]) -> str:
    head = chunks[0]
    title = " | ".join(x for x in (file, head.get("document_number"), head.get("title")) if x)
    body = "\n\n".join(f"=== {where(c)} ===\n{c['text']}" for c in chunks)
    return f"Document: {title}\n\n{body}"


def cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def column_ok(quote: str, column: str, date: str, text: str) -> bool:
    """For a table row: the date is in the cell under `column`, using the nearest header row above the quote."""
    row = cells(quote)
    at = text.find(quote.strip())
    above = text[:at] if at >= 0 else text
    headers = [ln for ln in above.splitlines() if "|" in ln and flat(column) in flat(ln)]
    if not headers:
        return False
    header = cells(headers[-1])
    if len(header) != len(row):
        return False
    return any(flat(h) == flat(column) and date in find_dates(cell) for h, cell in zip(header, row, strict=True))


def check(item: dict, chunks: list[dict]) -> tuple[dict | None, str | None]:
    """The item with where it was found, or None and why it was dropped (EXP-3)."""
    quote = item["quote"].strip()
    chunk = next((c for c in chunks if quote and flat(quote) in flat(c["text"])), None)
    if chunk is None:
        return None, "quote not in the document"
    if item["date"] not in find_dates(quote):
        return None, "date not in the quote"
    if item["column"].strip() and not column_ok(quote, item["column"].strip(), item["date"], chunk["text"]):
        return None, "date not under that column"
    return item | {"page": chunk.get("page"), "sheet": chunk.get("sheet"), "section": chunk.get("section")}, None


def plus_years(d: dt.date, years: int) -> dt.date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def due_date(item: dict) -> tuple[str, bool]:
    """The date it lapses, and whether that date was worked out rather than printed (EXP-4)."""
    if item["kind"] == "sds" and item["date_type"] == "issued":
        return plus_years(dt.date.fromisoformat(item["date"]), SDS_REVIEW_YEARS).isoformat(), True
    return item["date"], False


def status(due: str, check_date: dt.date, days: int) -> str:
    d = dt.date.fromisoformat(due)
    if d < check_date:
        return "expired"
    return "expiring" if (d - check_date).days <= days else "current"


ID = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b|\bW\d{2}\b")


def ids(holder: str) -> set[str]:
    """Identifiers in a holder: plant IDs, serial numbers, worker IDs ("PL-11", "SAMPLE-VLC-0091", "W12")."""
    return set(ID.findall(holder))


def name(holder: str) -> str:
    """The holder without its bracketed IDs: "Daniel Esposito (W12)" -> "danielesposito"."""
    return flat(re.sub(r"\(.*?\)", "", holder))


def same_thing(a: dict, b: dict) -> bool:
    """The same date recorded twice (EXP-5): same kind and due date, and either the same holder and thing in one
    document, or a matching holder (a shared ID, or the same name) in two documents, such as a certificate and a phone
    photo of it, or a licence card and the training matrix's row for it."""
    if a["kind"] != b["kind"] or a["due"] != b["due"]:
        return False
    if a["file"] == b["file"]:
        return (flat(a["what"]), flat(a["holder"])) == (flat(b["what"]), flat(b["holder"]))
    return bool(ids(a["holder"]) & ids(b["holder"])) or name(a["holder"]) == name(b["holder"])


def finish(items: list[dict], check_date: dt.date, days: int, doc_types: dict[str, str] | None = None) -> list[dict]:
    """Add each item's due date and status, merge repeats (preferring a printed date to a derived one), and mark an
    expired item replaced if a later, current one exists for the same thing and holder (EXP-5), unless only a register
    says so (EXP-7). `doc_types` maps each file to its document type from ingestion. Soonest first."""
    dated = []
    for it in items:
        due, derived = due_date(it)
        dated.append(it | {"due": due, "derived": derived, "rule": SDS_RULE if derived else None})
    merged: list[dict] = []
    # Printed dates before derived ones, and documents before photos of them, so those are the ones kept.
    for it in sorted(dated, key=lambda i: (i["derived"], Path(i["file"]).suffix.lower() in PHOTOS)):
        source = {"file": it["file"], "page": it.get("page"), "sheet": it.get("sheet")}
        match = next((m for m in merged if same_thing(m, it)), None)
        if match is not None:
            if source not in match["sources"]:
                match["sources"].append(source)
            continue
        merged.append(it | {"status": status(it["due"], check_date, days), "sources": [source]})

    mark_renewals(merged, doc_types or {})
    return sorted(merged, key=lambda i: (i["due"], i["file"], i["holder"]))


def only_registers(item: dict, doc_types: dict[str, str]) -> bool:
    """Every source of the date is a register or matrix, with no certificate, licence or report behind it."""
    return all(doc_types.get(s["file"]) in REGISTERS for s in item["sources"])


def mark_renewals(items: list[dict], doc_types: dict[str, str]) -> None:
    """Give each expired item `replaced_by` when a later, current item exists for the same thing and holder (EXP-5),
    and `claimed_by` when only a register says so against a document that shows it expired (EXP-7)."""

    def later_for(o: dict, it: dict) -> bool:
        return (
            o is not it
            and o["kind"] == it["kind"]
            and flat(o["what"]) == flat(it["what"])
            and (bool(ids(o["holder"]) & ids(it["holder"])) or name(o["holder"]) == name(it["holder"]))
            and o["due"] > it["due"]
            and o["status"] != EXPIRED
        )

    for it in items:
        later = [o for o in items if later_for(o, it)] if it["status"] == EXPIRED else []
        backed = [o for o in later if only_registers(it, doc_types) or not only_registers(o, doc_types)]
        claims = [o for o in later if o not in backed]
        it["replaced_by"] = backed[0]["due"] if backed else None
        it["claimed_by"] = {"due": claims[0]["due"], "file": claims[0]["file"]} if claims and not backed else None


def extract(chat, docs: dict[str, list[dict]]) -> tuple[list[dict], list[dict], list]:
    def one(file: str):
        chunks = docs[file]
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(file, chunks)}]
        result = chat.complete(messages, schema=SCHEMA, schema_name="expiries")
        kept, dropped = [], []
        for item in result.data["items"]:
            ok, why = check(item, chunks)
            if ok:
                kept.append(ok | {"file": file, "document_number": chunks[0].get("document_number")})
            else:
                dropped.append(item | {"file": file, "dropped": why})
        return kept, dropped, result.usage

    with ThreadPoolExecutor(WORKERS) as pool:
        replies = list(pool.map(one, sorted(docs)))
    return [i for k, _, _ in replies for i in k], [d for _, d, _ in replies for d in d], [u for _, _, u in replies]


def summarise(items: list[dict], dropped: list[dict]) -> dict:
    counts = {s: sum(1 for i in items if i["status"] == s) for s in ("expired", "expiring", "current")}
    return {
        "items": len(items),
        **counts,
        "expired_not_replaced": sum(1 for i in items if i["status"] == "expired" and not i["replaced_by"]),
        "derived": sum(1 for i in items if i["derived"]),
        "dropped": len(dropped),
    }


def check_date() -> dt.date:
    import os

    from ingestion.config import require

    require()  # loads .env
    value = os.environ.get("PACKCHECK_CHECK_DATE", "").strip()
    return dt.date.fromisoformat(value) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else dt.date.today()


def relink(path: Path = OUT, chunks: Path = CHUNKS_PATH) -> dict:
    """Apply the renewal rules again to a saved register, without new model calls (EXP-7)."""
    register = json.loads(path.read_text())
    doc_types = {f: c[0].get("doc_type", "") for f, c in load_documents(chunks).items()}
    mark_renewals(register["items"], doc_types)
    register["summary"] = summarise(register["items"], register.get("dropped", []))
    register["relinked_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    path.write_text(json.dumps(register, indent=2, ensure_ascii=False) + "\n")
    return register


def main(argv: list[str]) -> int:
    import llm

    if "--relink" in argv:
        if not OUT.exists():
            print("No register yet. Run: uv run python -m expiries")
            return 1
        register = relink()
        print_items(register["items"])
        print(f"  -> {OUT.relative_to(ROOT)} (renewals marked again, no model calls)")
        return 0
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else DEFAULT_DAYS
    try:
        chat = llm.chat_model()
    except SettingsError as e:
        print(e)
        return 1
    if not CHUNKS_PATH.exists():
        print("No chunks yet. Run: uv run python -m ingestion.chunk")
        return 1

    when = check_date()
    docs = load_documents()
    doc_types = {f: chunks[0].get("doc_type", "") for f, chunks in docs.items()}
    items, dropped, usages = extract(chat, docs)
    items = finish(items, when, days, doc_types)
    summary = summarise(items, dropped)
    register = {
        "check_date": when.isoformat(),
        "expiring_days": days,
        "model": chat.settings.deployment,
        "prompt_version": PROMPT_VERSION,
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "documents": sorted(docs),
        "usage": {
            "calls": len(usages),
            "input_tokens": sum(u.input_tokens for u in usages),
            "output_tokens": sum(u.output_tokens for u in usages),
        },
        "summary": summary,
        "items": items,
        "dropped": dropped,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(register, indent=2, ensure_ascii=False) + "\n")

    print(
        f"{summary['items']} dates from {len(docs)} documents, as of {when:%d %B %Y}: {summary['expired']} expired "
        f"({summary['expired_not_replaced']} with no later replacement), {summary['expiring']} expiring within {days} "
        f"days, {summary['current']} current; {summary['dropped']} dropped by the checks. "
        f"{register['usage']['input_tokens']} in, {register['usage']['output_tokens']} out"
    )
    print_items(items)
    for d in dropped:
        print(f"  DROPPED   {d['date']}  {d['holder'][:28]:<28} {d['what'][:40]:<40} ({d['dropped']})")
    print(f"  -> {OUT.relative_to(ROOT)}")
    return 0


def print_items(items: list[dict]) -> None:
    for i in items:
        if i["status"] != "current":
            note = f" (replaced, now {i['replaced_by']})" if i["replaced_by"] else ""
            if i.get("claimed_by"):
                note += f" (only {i['claimed_by']['file']} says {i['claimed_by']['due']})"
            note += " [derived]" if i["derived"] else ""
            line = f"  {i['status'].upper():<9} {i['due']}  {i['holder'][:28]:<28} "
            line += f"{i['what'][:40]:<40} {i['file'][:30]}"
            print(line + note)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
