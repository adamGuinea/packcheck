"""Consistency checks for the synthetic pack sources (#6).

    .venv/bin/python tools/synthpack/check.py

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
                    for col, v in zip(cols, row):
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

    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)" if problems else "No consistency problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
