"""The document audit pass (#40): problems inside the pack's documents, whatever a principal asks.

    uv run python -m audit          # build data/cache/audit/findings.json (run uv run python -m expiries first)
    uv run python -m audit --refresh-expiries   # redo only the expired-item findings from the register (no model calls)

Five sources of findings, one list (AUD-1):

1. Each document on its own (model): review dates passed or missing, blank
   signatures and sign-ons, register entries open past their due date, and a
   document that contradicts itself or cites a standard it says it has replaced.
2. Referenced documents that aren't in the pack (code only): every document
   number one document cites is looked for among the pack's own (AUD-3).
3. Each SWMS or JHA against the procedures it cites (model): steps that
   contradict what the procedure requires (AUD-4).
4. Each procedure against the completed records of a form it cites (model):
   records missing up to the check date, blank sign-offs (AUD-6).
5. The expiry register (#19): items expired at the check date with no current
   replacement (AUD-5).

Each finding has a document, where in it, a one-line reason and a quote, checked
against the document as for requirements and expiries. The gap checker (#18)
reads this file and takes the findings into account for each requirement
(GAP-9); any no requirement uses are reported as outside the principal's
requirements.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from expiries.build import OUT as EXPIRY_REGISTER
from expiries.build import check_date
from ingestion.chunk import CHUNKS_PATH
from ingestion.config import ROOT, SettingsError
from ingestion.parse import flat
from requirements.extract import CATEGORIES

OUT = ROOT / "data" / "cache" / "audit" / "findings.json"
PROMPT_VERSION = 4
WORKERS = 4

CHECKS = ["review", "signature", "register", "contradiction", "reference", "expiry", "other"]
STATUSES = ["Partial", "Missing", "Expired"]
SOURCES = ("expiry", "reference", "comparison", "document")
FIELDS = ("check", "category", "status", "reason")
DOC_NUMBER = re.compile(r"\bIVH-[A-Z]{2,4}-[A-Z]{2,4}-\d{3}\b")
COMPARE_FROM = {"swms", "jha"}  # doc_type of the document whose steps are compared
COMPARE_TO = {"procedure"}  # doc_type of the cited document it must agree with

# The category a missing document's number points to (IVH-HSE-SWMS-003 -> SWMS).
CODE_CATEGORY = {
    "SWMS": "Safe work method statements",
    "JHA": "Safe work method statements",
    "PRO": "Safety management system",
    "PLN": "Safety management system",
    "POL": "HSE policy and leadership",
    "REG": "Safety management system",
}

DOCUMENT_SYSTEM = """You audit one document from a supplier's compliance pack the way a prequalification assessor would,
looking for problems in the document itself. The check date is {date}.

Report only these kinds of problem, and only when the document shows them:
- review: a review or "next review" date that has passed at the check date, or a controlled document (procedure,
  SWMS, JHA, plan, policy) that has no review date at all.
- signature: a signature, approval, date or worker sign-on the document calls for that is blank or missing (an empty
  sign-on table, a blank "Signed" or "Date" field).
- register: a register or log entry the document itself shows still open or not done after its due date (for example
  a corrective action marked open with a due date before the check date), or records the document says are kept daily,
  weekly or monthly whose latest entry is well before the check date.
- contradiction: the document contradicts itself, or cites a standard or document it says elsewhere has been replaced.
- other: another problem an assessor would reject the document for (in another company's name, the wrong revision).

Don't report:
- expiry or due dates of insurance, licences, tickets, certificates, inspections, calibrations or safety data sheets:
  another check covers those;
- actions or items whose status the document doesn't show (a report listing actions doesn't show whether they were
  later closed);
- things the document doesn't need, or style and wording;
- "SAMPLE", "fictional" or "not a real policy" markings, and sample numbers: this is a demonstration pack and every
  document carries them on purpose.

For each problem give:
- check: review, signature, register, contradiction or other.
- category: the area it affects, from the list.
- status: "Partial" when the document has a problem; "Missing" when something it must contain isn't there.
- reason: one specific sentence: what's wrong and where.
- quote: exact words copied from the document that show the problem or where it is. For something missing, the
  heading or field where it should be.

If the document has no such problems, return an empty list."""

COMPARE_SYSTEM = """You compare a supplier's SWMS or JHA with a procedure of the supplier's that it cites. Report where
the SWMS or JHA's steps or rules contradict what the procedure requires: who must do something, what must happen
before or during the work, or something the procedure forbids. Only real contradictions, not differences in detail or
wording, and not things one document covers and the other doesn't mention.

For each contradiction give:
- check: "contradiction".
- category: the area it affects, from the list.
- status: "Partial".
- reason: one specific sentence naming both documents and what each says.
- quote: exact words copied from the SWMS or JHA.
- procedure_quote: exact words copied from the procedure.

If there are none, return an empty list."""

RECORDS_SYSTEM = """You compare a supplier's procedure with completed records of a form the procedure requires
(checklists, logs, inspection sheets). The check date is {date}. Report where the records show the procedure
isn't being followed:
- records missing for a period the procedure requires them up to the check date (for example a daily check whose latest
  record is weeks or months before the check date);
- required fields, signatures or sign-offs left blank on the records;
- faults or failures recorded without the follow-up the procedure requires.
Only what the records show, not what the procedure asks that the records can't show.

For each problem give:
- check: "register".
- category: the area it affects, from the list.
- status: "Partial".
- reason: one specific sentence naming both documents, what the procedure requires and what the records show.
- quote: exact words copied from the records.
- procedure_quote: exact words copied from the procedure.

If there are none, return an empty list."""

COMPARE_RECORDS_FROM = {"procedure"}  # a procedure ...
COMPARE_RECORDS_TO = {"record"}  # ... and completed records of a form it cites (AUD-6)


def finding_schema(compare: bool) -> dict:
    props = {
        "check": {"type": "string", "enum": [*CHECKS[:4], "other"]},
        "category": {"type": "string", "enum": CATEGORIES},
        "status": {"type": "string", "enum": STATUSES[:2]},
        "reason": {"type": "string"},
        "quote": {"type": "string"},
    }
    if compare:
        props["procedure_quote"] = {"type": "string"}
    return {
        "type": "object",
        "properties": {
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": props,
                    "required": list(props),
                    "additionalProperties": False,
                },
            }
        },
        "required": ["findings"],
        "additionalProperties": False,
    }


def load_documents(path=CHUNKS_PATH) -> dict[str, list[dict]]:
    """Chunks by file, current documents only (a superseded revision isn't what's being relied on)."""
    docs: dict[str, list[dict]] = {}
    for line in path.read_text().splitlines():
        c = json.loads(line)
        if not c.get("superseded"):
            docs.setdefault(c["file"], []).append(c)
    return docs


def where(chunk: dict) -> str:
    return ", ".join(
        x for x in (f"page {chunk['page']}" if chunk.get("page") else "", chunk.get("sheet"), chunk.get("section")) if x
    )


def document_text(file: str, chunks: list[dict]) -> str:
    head = chunks[0]
    title = " | ".join(x for x in (file, head.get("document_number"), head.get("revision"), head.get("title")) if x)
    return f"Document: {title}\n\n" + "\n\n".join(f"=== {where(c) or 'text'} ===\n{c['text']}" for c in chunks)


def locate(quote: str, chunks: list[dict]) -> dict | None:
    q = flat(quote)
    return next((c for c in chunks if q and q in flat(c["text"])), None)


def place(file: str, chunks: list[dict], quote: str) -> dict:
    """Where a finding's quote is, and whether it was found at all."""
    c = locate(quote, chunks)
    head = c or chunks[0]
    return {
        "file": file,
        "document_number": chunks[0].get("document_number"),
        "page": head.get("page"),
        "sheet": head.get("sheet"),
        "section": head.get("section"),
        "quote": quote.strip(),
        "quote_verified": c is not None,
    }


def audit_document(chat, file: str, chunks: list[dict], when: dt.date) -> tuple[list[dict], object]:
    messages = [
        {"role": "system", "content": DOCUMENT_SYSTEM.format(date=f"{when:%d %B %Y}")},
        {"role": "user", "content": document_text(file, chunks)},
    ]
    result = chat.complete(messages, schema=finding_schema(compare=False), schema_name="audit")
    out = [
        {"source": "document", **{k: f[k] for k in FIELDS}, **place(file, chunks, f["quote"])}
        for f in result.data["findings"]
    ]
    return out, result.usage


def referenced(docs: dict[str, list[dict]]) -> dict[str, dict[str, str]]:
    """For each document, the document numbers it cites and the line each first appears in."""
    out: dict[str, dict[str, str]] = {}
    for file, chunks in docs.items():
        own = chunks[0].get("document_number")
        for c in chunks:
            for line in c["text"].splitlines():
                for number in DOC_NUMBER.findall(line):
                    if number != own:
                        out.setdefault(file, {}).setdefault(number, line.strip())
    return out


def missing_references(docs: dict[str, list[dict]]) -> list[dict]:
    """Documents the pack cites that aren't in it (AUD-3): one finding per missing number, with every place cited."""
    present = {c.get("document_number") for chunks in docs.values() for c in chunks}
    cited: dict[str, list[tuple[str, str]]] = {}
    for file, numbers in referenced(docs).items():
        for number, line in numbers.items():
            if number not in present:
                cited.setdefault(number, []).append((file, line))
    findings = []
    for number, places in sorted(cited.items()):
        code = number.split("-")[2]
        files = [f for f, _ in places]
        first_file, first_line = places[0]
        findings.append(
            {
                "source": "reference",
                "check": "reference",
                "category": CODE_CATEGORY.get(code, "Other"),
                "status": "Missing",
                "reason": f"{number} is referred to in {', '.join(files)}, "
                "but no document with that number is in the pack.",
                **place(first_file, docs[first_file], first_line),
                "related": [{"file": f, "quote": line} for f, line in places[1:]],
            }
        )
    return findings


def cited_pairs(docs: dict[str, list[dict]], from_types: set[str], to_types: set[str]) -> list[tuple[str, str]]:
    """(document, a document it cites) for every pair of the given types in the pack."""
    by_number = {c[0].get("document_number"): f for f, c in docs.items() if c[0].get("document_number")}
    pairs = set()
    for file, numbers in referenced(docs).items():
        if docs[file][0].get("doc_type") not in from_types:
            continue
        for number in numbers:
            other = by_number.get(number)
            if other and other != file and docs[other][0].get("doc_type") in to_types:
                pairs.add((file, other))
    return sorted(pairs)


def comparison_pairs(docs: dict[str, list[dict]]) -> list[tuple[str, str]]:
    """(SWMS or JHA, a procedure it cites) for every such pair in the pack (AUD-4)."""
    return cited_pairs(docs, COMPARE_FROM, COMPARE_TO)


def records_pairs(docs: dict[str, list[dict]]) -> list[tuple[str, str]]:
    """(procedure, completed records of a form it cites) for every such pair in the pack (AUD-6)."""
    return cited_pairs(docs, COMPARE_RECORDS_FROM, COMPARE_RECORDS_TO)


def compare(chat, docs: dict[str, list[dict]], swms: str, procedure: str) -> tuple[list[dict], object]:
    """Where a SWMS or JHA contradicts a procedure it cites (AUD-4). Findings are placed in the SWMS."""
    user = (
        "SWMS OR JHA\n"
        + document_text(swms, docs[swms])
        + "\n\nPROCEDURE IT CITES\n"
        + document_text(procedure, docs[procedure])
    )
    return _compare(chat, docs, COMPARE_SYSTEM, user, swms, procedure, "contradictions")


def compare_records(
    chat, docs: dict[str, list[dict]], procedure: str, records: str, when: dt.date
) -> tuple[list[dict], object]:
    """Where completed records show a procedure isn't followed (AUD-6). Findings are placed in the records."""
    user = (
        "PROCEDURE\n"
        + document_text(procedure, docs[procedure])
        + "\n\nCOMPLETED RECORDS\n"
        + document_text(records, docs[records])
    )
    return _compare(chat, docs, RECORDS_SYSTEM.format(date=f"{when:%d %B %Y}"), user, records, procedure, "records")


def _compare(chat, docs, system: str, user: str, main: str, other: str, name: str) -> tuple[list[dict], object]:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    result = chat.complete(messages, schema=finding_schema(compare=True), schema_name=name)
    out = []
    for f in result.data["findings"]:
        related = place(other, docs[other], f["procedure_quote"])
        out.append(
            {
                "source": "comparison",
                **{k: f[k] for k in FIELDS},
                **place(main, docs[main], f["quote"]),
                "related": [{k: related[k] for k in ("file", "quote", "quote_verified", "section")}],
            }
        )
    return out, result.usage


EXPIRY_CATEGORY = {
    "licence": "Licences – high risk work",
    "training": "Training and competency",
    "inspection": "Plant and vehicle inspections",
    "calibration": "Plant and vehicle inspections",
    "sds": "Hazardous chemicals",
}


def expiry_category(item: dict) -> str:
    what = item["what"].lower()
    if item["kind"] == "insurance":
        if "motor" in what or "vehicle" in what:
            return "Insurance – motor vehicle and plant"
        if "workcover" in what or "compensation" in what:
            return "Insurance – workers' compensation"
        return "Insurance – public liability"
    if item["kind"] == "training" and "first aid" in what:
        return "First aid"
    return EXPIRY_CATEGORY.get(item["kind"], "Other")


def expiry_findings(register: dict) -> list[dict]:
    """Expired items with no current replacement, from the expiry register (AUD-5). Expiring ones aren't gaps yet."""
    out = []
    for i in register["items"]:
        if i["status"] != "expired" or i.get("replaced_by"):
            continue
        verb = "expired on" if i["date_type"] == "expires" else "was due on"
        subject = (
            f"The safety data sheet review for {i['what']}" if i["kind"] == "sds" else f"{i['what']} for {i['holder']}"
        )
        derived = f" ({i['rule']})" if i.get("derived") else ""
        claim = i.get("claimed_by")
        claimed = (
            f" {claim['file']} gives a later date ({dt.date.fromisoformat(claim['due']):%d/%m/%Y}), but no newer "
            "certificate, licence or report in the pack backs it up."
            if claim
            else ""
        )
        out.append(
            {
                "source": "expiry",
                "check": "expiry",
                "category": expiry_category(i),
                "status": "Expired",
                "reason": f"{subject} {verb} {dt.date.fromisoformat(i['due']):%d/%m/%Y}, "
                f"before the check date, with no current replacement in the pack{derived}.{claimed}",
                "file": i["file"],
                "document_number": i.get("document_number"),
                "page": i.get("page"),
                "sheet": i.get("sheet"),
                "section": i.get("section"),
                "quote": i["quote"],
                "quote_verified": True,  # checked when the register was built (EXP-3)
            }
        )
    return out


def number(findings: list[dict]) -> list[dict]:
    order = {"expiry": 0, "reference": 1, "comparison": 2, "document": 3}
    ordered = sorted(findings, key=lambda f: (order[f["source"]], f["file"], f.get("page") or 0))
    return [{"id": f"P-{i:03d}", **f} for i, f in enumerate(ordered, 1)]


def refresh_expiries(path: Path = OUT, register_path: Path = EXPIRY_REGISTER) -> dict:
    """Redo only the expired-item findings from the current expiry register, keeping every other finding, without new
    model calls (#43). For when the register's rules change but the documents haven't."""
    saved = json.loads(path.read_text())
    register = json.loads(register_path.read_text())
    kept = [{k: v for k, v in f.items() if k != "id"} for f in saved["findings"] if f["source"] != "expiry"]
    findings = number(expiry_findings(register) + kept)
    saved["findings"] = findings
    saved["summary"] = {
        "findings": len(findings),
        "by_source": {s: sum(1 for f in findings if f["source"] == s) for s in SOURCES},
        "unverified_quotes": sum(1 for f in findings if not f["quote_verified"]),
    }
    saved["expiries_refreshed_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    path.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n")
    return saved


def main(argv: list[str]) -> int:
    import llm

    if "--refresh-expiries" in argv:
        if not OUT.exists() or not EXPIRY_REGISTER.exists():
            print("Build the expiry register and the audit first: uv run python -m expiries && uv run python -m audit")
            return 1
        out = refresh_expiries()
        for f in out["findings"]:
            if f["source"] == "expiry":
                print(f"  {f['id']} {f['status']:<8} {f['file'][:32]:<32} {f['reason'][:90]}")
        print(f"{out['summary']['findings']} findings -> {OUT.relative_to(ROOT)} (expiries redone, no model calls)")
        return 0
    try:
        chat = llm.chat_model()
    except SettingsError as e:
        print(e)
        return 1
    if not EXPIRY_REGISTER.exists():
        print("Build the expiry register first: uv run python -m expiries")
        return 1

    when = check_date()
    docs = load_documents()
    register = json.loads(EXPIRY_REGISTER.read_text())
    pairs = comparison_pairs(docs)
    record_pairs = records_pairs(docs)

    with ThreadPoolExecutor(WORKERS) as pool:
        per_doc = list(pool.map(lambda f: audit_document(chat, f, docs[f], when), sorted(docs)))
        compared = list(pool.map(lambda p: compare(chat, docs, *p), pairs))
        compared += list(pool.map(lambda p: compare_records(chat, docs, *p, when), record_pairs))
    usages = [u for _, u in per_doc + compared]
    findings = number(
        expiry_findings(register)
        + missing_references(docs)
        + [f for fs, _ in compared for f in fs]
        + [f for fs, _ in per_doc for f in fs]
    )

    by_source = {s: sum(1 for f in findings if f["source"] == s) for s in SOURCES}
    out = {
        "check_date": when.isoformat(),
        "model": chat.settings.deployment,
        "prompt_version": PROMPT_VERSION,
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "documents": len(docs),
        "comparisons": [{"swms": a, "procedure": b} for a, b in pairs]
        + [{"procedure": a, "records": b} for a, b in record_pairs],
        "usage": {
            "calls": len(usages),
            "input_tokens": sum(u.input_tokens for u in usages),
            "output_tokens": sum(u.output_tokens for u in usages),
        },
        "summary": {
            "findings": len(findings),
            "by_source": by_source,
            "unverified_quotes": sum(1 for f in findings if not f["quote_verified"]),
        },
        "findings": findings,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")

    print(
        f"{len(findings)} findings from {len(docs)} documents and {len(pairs) + len(record_pairs)} comparisons, "
        f"as of {when:%d %B %Y}: "
        + ", ".join(f"{n} {s}" for s, n in by_source.items())
        + f"; {out['summary']['unverified_quotes']} unverified quotes. "
        f"{out['usage']['input_tokens']} in, {out['usage']['output_tokens']} out"
    )
    for f in findings:
        flag = "" if f["quote_verified"] else " [quote not found]"
        print(f"  {f['id']} {f['status']:<8} {f['check']:<13} {f['file'][:32]:<32} {f['reason'][:95]}{flag}")
    print(f"  -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
