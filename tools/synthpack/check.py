"""Consistency checks for the synthetic pack sources (#6).

    uv run python tools/synthpack/check.py

Checks the clean baseline against the register's check date, so no
unrecorded defects slip in. Run it before every build; #7 will add its
planted defects to an allow-list once they exist.

- Every non-todo document has its source file.
- No review date falls before the check date (except superseded revisions).
- Nothing is issued after the check date.
- Spreadsheet rows have exactly one cell per column.
- No spreadsheet "next due" / "due date" falls before the check date,
  unless the row is closed.
- No "last done" / "closed" date falls after the check date.
- SWMS sign-on dates are on or after the document's issue date.
- Every worker ID used in the sources exists in the supplier profile.

And for the seeded defects in defects.yaml (#7):

- IDs are unique and sequential; kinds and expected statuses are valid.
- Every patch targets a real document and applies exactly as written.
- Every evidence string appears in the seeded document's text.
- The check date matches the register.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main() -> int:
    reg = yaml.safe_load((HERE / "register.yaml").read_text())
    check = reg["meta"]["check_date"]
    profile = (ROOT / "docs" / "supplier-profile.md").read_text()
    workers = set(re.findall(r"^\| (W\d\d) \|", profile, re.M))
    problems: list[str] = []

    for d in reg["documents"]:
        if d["status"] == "todo":
            continue
        did = d["id"]
        if d.get("review") and d["review"] < check and not d.get("superseded"):
            problems.append(f"{did}: review date {d['review']} is before the check date {check}")
        if d["issued"] > check:
            problems.append(f"{did}: issued {d['issued']} after the check date {check}")

        src = HERE / "content" / (did + (".yaml" if d["format"] == "xlsx" else ".md"))
        if not src.exists():
            problems.append(f"{did}: source {src.relative_to(ROOT)} is missing")
            continue
        text = src.read_text()

        for wid in set(re.findall(r"\bW\d\d\b", text)) - workers:
            problems.append(f"{did}: worker {wid} is not in docs/supplier-profile.md")

        if d["format"] == "xlsx":
            spec = yaml.safe_load(text)
            for sh in spec["sheets"]:
                cols = [c.lower() for c in sh["columns"]]
                for row in sh.get("rows", []):
                    where = f"{did}/{sh['name']}/{row[0]}"
                    if len(row) != len(cols):
                        problems.append(f"{where}: {len(row)} cells for {len(cols)} columns (unquoted comma?)")
                        continue
                    closed = "Closed" in row
                    for col, v in zip(cols, row, strict=True):
                        if not isinstance(v, dt.date):
                            continue
                        if ("next due" in col or col == "due date") and v < check and not closed:
                            problems.append(f"{where}: {col} {v} is before the check date")
                        if ("last done" in col or "closed" in col or col == "date") and v > check:
                            problems.append(f"{where}: {col} {v} is after the check date")
        else:
            for m in re.finditer(r"^\| [^|]+ \| (W\d\d) \|.*?\| (\d{2}/\d{2}/\d{4}) \|$", text, re.M):
                signed = dt.datetime.strptime(m[2], "%d/%m/%Y").date()
                if signed < d["issued"]:
                    problems.append(f"{did}: {m[1]} signed on {m[2]}, before issue {d['issued']}")
                if signed > check:
                    problems.append(f"{did}: {m[1]} signed on {m[2]}, after the check date")

    problems += check_defects(reg)
    problems += check_mess(reg)

    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)" if problems else "No consistency problems")
    return 1 if problems else 0


KINDS = {"defect", "expiring", "extraction", "decoy"}
STATUSES = {"Met", "Partial", "Missing", "Expired"}


def check_defects(reg: dict) -> list[str]:
    sys.path.insert(0, str(HERE))
    import build

    spec = yaml.safe_load((HERE / "defects.yaml").read_text())
    docs = {d["id"]: d for d in reg["documents"]}
    meta = reg["meta"]
    problems: list[str] = []

    if spec["check_date"] != meta["check_date"]:
        problems.append(f"defects.yaml check_date {spec['check_date']} != register {meta['check_date']}")

    for n, d in enumerate(spec["defects"], 1):
        did = d.get("id", f"#{n}")
        if did != f"D{n:02d}":
            problems.append(f"{did}: expected id D{n:02d} (ids must be sequential)")
        if d.get("doc") not in docs:
            problems.append(f"{did}: unknown doc {d.get('doc')!r}")
            continue
        if d.get("kind") not in KINDS:
            problems.append(f"{did}: kind {d.get('kind')!r} not in {sorted(KINDS)}")
        if d.get("expected_status") not in STATUSES:
            problems.append(f"{did}: expected_status {d.get('expected_status')!r} not in {sorted(STATUSES)}")
        for field in ("area", "location", "note"):
            if not d.get(field):
                problems.append(f"{did}: missing {field}")
        if d.get("kind") == "defect" and not d.get("patches"):
            problems.append(f"{did}: a defect needs patches")
        for p in d.get("patches", []):
            if p.get("doc", d["doc"]) not in docs:
                problems.append(f"{did}: patch targets unknown doc {p.get('doc')!r}")

    # Apply every document's patches to its clean source, as the build would.
    seeded_text: dict[str, str] = {}
    for doc in reg["documents"]:
        patches = build.patches_for(doc["id"], spec["defects"])
        patched = build.apply_register(doc, patches)
        if patched is None:
            continue
        try:
            seeded_text[doc["id"]] = build.fill(build.render_source(patched, meta, patches), patched, meta)
        except (ValueError, KeyError) as e:
            problems.append(str(e))

    for d in spec["defects"]:
        ev = d.get("evidence")
        if ev and d["doc"] in seeded_text:
            flat = re.sub(r"\s+", " ", seeded_text[d["doc"]])
            if re.sub(r"\s+", " ", ev) not in flat:
                problems.append(f"{d['id']}: evidence {ev!r} not in seeded {d['doc']}")
    return problems


def check_mess(reg: dict) -> list[str]:
    """mess.yaml (#8): scans, photos and copies point at real, present documents."""
    spec = yaml.safe_load((HERE / "mess.yaml").read_text())
    defects = yaml.safe_load((HERE / "defects.yaml").read_text())["defects"]
    removed = {p.get("doc", d["doc"]) for d in defects for p in d.get("patches", []) if p.get("remove")}
    docs = {d["id"]: d for d in reg["documents"]}
    files = {d["file"] for d in reg["documents"]}
    problems: list[str] = []
    seen: set[str] = set()

    for kind in ("scans", "photos", "copies"):
        for item in spec.get(kind) or []:
            doc = docs.get(item.get("doc"))
            if doc is None:
                problems.append(f"mess {kind}: unknown doc {item.get('doc')!r}")
                continue
            if doc["id"] in removed:
                problems.append(f"mess {kind}: {doc['id']} is removed from the pack by a seeded defect")
            if kind == "scans" and doc["format"] != "pdf":
                problems.append(f"mess scans: {doc['id']} is {doc['format']}; only PDFs are scanned")
            if kind == "photos" and not item["file"].lower().endswith(".jpg"):
                problems.append(f"mess photos: {item['file']} should be a .jpg")
            if kind == "copies" and Path(item["file"]).suffix != Path(doc["file"]).suffix:
                problems.append(f"mess copies: {item['file']} should keep the {doc['format']} extension")
            if kind != "scans":
                if item["file"] in files or item["file"] in seen:
                    problems.append(f"mess {kind}: file name {item['file']!r} is already used")
                seen.add(item["file"])
    return problems


if __name__ == "__main__":
    sys.exit(main())
