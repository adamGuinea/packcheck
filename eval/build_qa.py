"""Validate the golden Q&A set and write eval/qa.jsonl (#9).

    uv run python eval/build_qa.py

Reads eval/qa.yaml (the hand-written source of truth) and checks it against
the BUILT pack in data/synthetic/, read roughly the way a parser would:
PDF text by page, Word paragraphs and tables, and Excel rows with dates
shown as dd/mm/yyyy. Rebuild the pack first if its sources changed.

For every question:
- answerable: each source file exists, and each evidence string appears in
  it (whitespace-insensitive). PDF page numbers are worked out from the
  evidence and written to qa.jsonl.
- unanswerable: every string in `absent` appears nowhere in the pack, so
  the expected answer really is "not found in this pack".

Scanned PDFs (#8) have no text layer, so they are checked against the
same document rendered digitally, and their sources are marked "ocr": true.

It also checks the fixed Gate 1 subset (20 ids, 3 unanswerable) and marks
those rows with "gate1": true.
"""

from __future__ import annotations

import collections
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "synthpack"))  # build.py, to read scanned documents
PACK = ROOT / "data" / "synthetic"
SRC = ROOT / "eval" / "qa.yaml"
OUT = ROOT / "eval" / "qa.jsonl"
CATEGORIES = {"lookup", "date", "people", "cross_doc", "unanswerable"}
NOT_FOUND = "Not found in this pack."


def flat(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def cell(v) -> str:
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%d/%m/%Y")
    return "" if v is None else str(v)


def scanned_sources() -> dict[str, str]:
    """Scanned pack file name -> register doc id. These PDFs have no text layer."""
    import build

    _, docs = build.load_register()
    by_id = {d["id"]: d for d in docs}
    return {by_id[s["doc"]]["file"]: s["doc"] for s in build.load_mess()["scans"]}


def read_pack() -> dict[str, list[str]]:
    """File name -> list of 'pages' of text. PDFs have real pages; other files have one.

    Scanned PDFs have no text layer, so their text comes from the same document
    rendered digitally (defects included): what a perfect OCR pass would read."""
    import tempfile

    import build
    import docx
    import openpyxl
    from pypdf import PdfReader

    scanned = scanned_sources()
    pack: dict[str, list[str]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for f in sorted(PACK.iterdir()):
            if f.suffix == ".pdf" and f.name in scanned:
                digital = build.digital_pdf(scanned[f.name], Path(tmp) / "digital.pdf")
                pack[f.name] = [p.extract_text() or "" for p in PdfReader(str(digital)).pages]
            elif f.suffix == ".pdf":
                pack[f.name] = [p.extract_text() or "" for p in PdfReader(str(f)).pages]
            elif f.suffix == ".docx":
                d = docx.Document(str(f))
                parts = [p.text for p in d.paragraphs]
                for t in d.tables:
                    for r in t.rows:
                        parts.append(" | ".join(c.text for c in r.cells))
                pack[f.name] = ["\n".join(parts)]
            elif f.suffix == ".xlsx":
                wb = openpyxl.load_workbook(str(f))
                rows = []
                for ws in wb:
                    for r in ws.iter_rows(values_only=True):
                        rows.append(" | ".join(cell(v) for v in r if v is not None))
                pack[f.name] = ["\n".join(rows)]
    return pack


def main() -> int:
    spec = yaml.safe_load(SRC.read_text())
    pack = read_pack()
    scanned = scanned_sources()
    pack_flat = {name: [flat(p) for p in pages] for name, pages in pack.items()}
    everything = "".join("".join(p) for p in pack_flat.values())
    reg = yaml.safe_load((ROOT / "tools" / "synthpack" / "register.yaml").read_text())
    numbers = {d["file"]: d["number"] for d in reg["documents"]}
    defects = {r["id"] for r in csv.DictReader((ROOT / "eval" / "defects.csv").open())}

    problems: list[str] = []
    rows = []
    for n, q in enumerate(spec["questions"], 1):
        qid = q.get("id")
        if qid != f"Q{n:03d}":
            problems.append(f"{qid}: expected id Q{n:03d} (ids must be sequential)")
        cat = q.get("category")
        if cat not in CATEGORIES:
            problems.append(f"{qid}: category {cat!r} not in {sorted(CATEGORIES)}")
        for d in q.get("defects", []):
            if d not in defects:
                problems.append(f"{qid}: unknown defect {d}")
        answerable = cat != "unanswerable"
        out_sources = []

        if answerable:
            if not q.get("sources"):
                problems.append(f"{qid}: answerable question needs sources")
            for s in q.get("sources", []):
                name = s["file"]
                if name not in pack:
                    problems.append(f"{qid}: file {name!r} is not in the pack")
                    continue
                evidence = s["evidence"] if isinstance(s["evidence"], list) else [s["evidence"]]
                page = None
                for ev in evidence:
                    hits = [i for i, p in enumerate(pack_flat[name], 1) if flat(ev) in p]
                    if not hits:
                        problems.append(f"{qid}: evidence {ev!r} not found in {name}")
                    elif name.endswith(".pdf") and page is None:
                        page = hits[0]
                out_sources.append(
                    {
                        "file": name,
                        "document_number": numbers.get(name, ""),
                        "page": page,
                        "location": s.get("location", ""),
                        "evidence": evidence,
                        "ocr": name in scanned,
                    }
                )
        else:
            if q.get("answer") != NOT_FOUND:
                problems.append(f"{qid}: unanswerable answer must be {NOT_FOUND!r}")
            if not q.get("absent"):
                problems.append(f"{qid}: unanswerable question needs `absent` terms to prove it")
            for term in q.get("absent", []):
                if flat(term) in everything:
                    problems.append(f"{qid}: {term!r} DOES appear in the pack, so it may be answerable")

        rows.append(
            {
                "id": qid,
                "category": cat,
                "question": q["question"].strip(),
                "answer": q["answer"].strip(),
                "answerable": answerable,
                "sources": out_sources,
                "defects": q.get("defects", []),
            }
        )

    gate1 = spec.get("gate1", [])
    by_id = {r["id"]: r for r in rows}
    if len(set(gate1)) != 20:
        problems.append(f"gate1 has {len(set(gate1))} distinct ids; Gate 1 (#15) uses 20")
    for g in gate1:
        if g not in by_id:
            problems.append(f"gate1: unknown id {g}")
    if sum(1 for g in gate1 if g in by_id and not by_id[g]["answerable"]) != 3:
        problems.append("gate1 must include exactly 3 unanswerable questions")
    for r in rows:
        r["gate1"] = r["id"] in gate1

    counts = collections.Counter(r["category"] for r in rows)
    if not 60 <= len(rows) <= 80:
        problems.append(f"{len(rows)} questions; the issue asks for 60-80")
    if counts["unanswerable"] < 10:
        problems.append(f"only {counts['unanswerable']} unanswerable questions; need at least 10")

    if problems:
        print("\n".join(problems))
        print(f"{len(problems)} problem(s); qa.jsonl not written")
        return 1
    with OUT.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    shown = OUT.relative_to(ROOT) if OUT.is_relative_to(ROOT) else OUT
    print(f"wrote {shown}: {len(rows)} questions " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
