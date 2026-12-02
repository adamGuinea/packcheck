"""Check the expiry register (#19) against the pack and the planted defects. No model calls.

    uv run python eval/expiry_register.py

Two checks (EV-19):

1. Every date is in its document. Each item's quote is looked up again in the
   pack's chunks and its printed date in the quote, independently of the build.
   A derived date (an SDS review, EXP-4) must have its printed issue date there.
2. The dated planted defects come out right at the check date: expired, expiring
   or current, as eval/defects.csv expects. The defects are matched to register
   items by file and a holder or name in the defect's note (EXPECTED below).

Exit code 0 only when both pass.
"""

from __future__ import annotations

import json
import sys

from run_qa import ROOT

from ingestion.chunk import CHUNKS_PATH, find_dates
from ingestion.parse import flat

REGISTER = ROOT / "data" / "cache" / "expiries" / "register.json"

# Which register item each dated defect is about, and the status it must have at the check date. "expired" means
# expired and not marked renewed: D12's plant register claims an inspection that no certificate backs up.
EXPECTED = [
    ("D01", "COC Public Liability 26-27.pdf", "", "insurance", "expired"),
    ("D06", "Training Matrix 2026 (current).xlsx", "Mulholland", "isolation", "expired"),
    ("D08", "Dan E HRWL.pdf", "Esposito", "licence", "current"),
    ("D11", "Motor Vehicle Insurance COC.pdf", "", "insurance", "expiring"),
    ("D12", "crane truck annual inspection 2026.pdf", "", "inspection", "expired"),
    ("D15", "plant register.xlsx", "SE-01", "calibration", "expired"),
    ("D16", "Training Matrix 2026 (current).xlsx", "Albrecht", "first aid", "expired"),
    ("D17", "Chem register + SDS list.xlsx", "", "solvent", "expired"),
]


def chunk_texts(path=CHUNKS_PATH) -> dict[str, list[str]]:
    texts: dict[str, list[str]] = {}
    for line in path.read_text().splitlines():
        c = json.loads(line)
        texts.setdefault(c["file"], []).append(c["text"])
    return texts


def date_in_document(item: dict, texts: dict[str, list[str]]) -> str | None:
    """None if the item's printed date is in its quote and the quote is in its file; otherwise what's wrong."""
    files = [s["file"] for s in item.get("sources") or [{"file": item["file"]}]]
    if not any(flat(item["quote"]) in flat(t) for f in files for t in texts.get(f, [])):
        return "quote not in the document"
    if item["date"] not in find_dates(item["quote"]):
        return "printed date not in the quote"
    if not item["derived"] and item["due"] != item["date"]:
        return "due date differs from the printed date but isn't marked derived"
    return None


def matches(item: dict, file: str, holder: str, what: str) -> bool:
    files = {s["file"] for s in item.get("sources") or []} | {item["file"]}
    text = flat(f"{item['holder']} {item['what']} {item['kind']}")
    return file in files and flat(holder) in text and flat(what) in text


def check_defects(items: list[dict]) -> list[dict]:
    rows = []
    for defect, file, holder, what, expected in EXPECTED:
        found = [i for i in items if matches(i, file, holder, what)]
        # An expired item marked renewed isn't a gap any more, so it doesn't count as "expired" here (#43).
        statuses = sorted({f"{i['status']}, renewed" if i.get("replaced_by") else i["status"] for i in found})
        rows.append(
            {
                "defect": defect,
                "expected": expected,
                "found": [f"{i['holder']} / {i['what']} / {i['due']}" for i in found],
                "statuses": statuses,
                "ok": bool(found) and statuses == [expected],
            }
        )
    return rows


def main() -> int:
    if not REGISTER.exists():
        print("No register yet. Run: uv run python -m expiries")
        return 1
    register = json.loads(REGISTER.read_text())
    items = register["items"]
    texts = chunk_texts()

    problems = [(i, why) for i in items if (why := date_in_document(i, texts))]
    print(f"Register: {len(items)} dates, check date {register['check_date']}, model {register['model']}")
    print(f"1. Every date in its document: {len(items) - len(problems)}/{len(items)}")
    for i, why in problems:
        print(f"   FAIL {i['holder'][:30]} / {i['what'][:30]} / {i['date']} in {i['file']}: {why}")

    rows = check_defects(items)
    print(f"2. Dated planted defects: {sum(r['ok'] for r in rows)}/{len(rows)}")
    for r in rows:
        mark = "PASS" if r["ok"] else "FAIL"
        got = ", ".join(r["statuses"]) or "not in the register"
        print(f"   {mark} {r['defect']} expected {r['expected']}, got {got}: {'; '.join(r['found'])[:110]}")
    return 0 if not problems and all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
