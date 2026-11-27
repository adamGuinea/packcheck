"""Gate 2 (#25): does the gap checker (#18) flag every planted defect, and nothing else?

    uv run python eval/gate2.py                                  # run POST /gaps on Queensland Hydro, then score it
    uv run python eval/gate2.py --document minres-isolation      # another principal document
    uv run python eval/gate2.py --report data/cache/gaps/qh-hs-gui-001.json   # score a saved gap report
    uv run python eval/gate2.py --no-save

Running the gap check needs the API up (it reads the same .env) and takes minutes:
about 8 and USD 1 for Queensland Hydro. The report is saved to data/cache/gaps/
(not committed: it repeats the requirements, REQ-4).

For each row of eval/defects.csv, a judge model sees the planted problem and every
finding in the report, and says (EV-18):

- in_scope: whether any requirement asks about what the problem affects. A gap
  checker can only flag what the principal asks for.
- flagged: whether a finding identifies this problem. For a defect that's a catch.
  For a decoy, an "extraction" row (current, but only readable by OCR) or an
  "expiring" row (current at the check date), it's a false positive.

Gate 2 passes when every in-scope defect is flagged and no decoy, extraction or
expiring row is. Findings that aren't Met and match no planted defect are listed:
a person decides whether each is a real gap in the pack or the checker's mistake.

Results go to eval/results/<date>-<commit>-gate2-<document>.json.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from run_qa import API, ROOT, api_is_up, git_state, option, results_path

DEFECTS = ROOT / "eval" / "defects.csv"
GAPS = ROOT / "data" / "cache" / "gaps"
DEFAULT_DOCUMENT = "qh-hs-gui-001"
SHOULD_FLAG = {"defect"}  # the others must not be flagged: decoy, extraction, expiring
WORKERS = 2  # each call carries every finding; grok-4.7's rate limit is the ceiling
GAP_TIMEOUT_S = 3600

JUDGE_SYSTEM = """You check a gap checker's findings against one planted problem in a supplier's compliance
document pack.
You're given the planted problem (its kind, the document, what's wrong and the expected status) and every finding the
gap checker made for a principal contractor's requirements: the requirement, the status (Met, Partial, Missing,
Expired), whether it applies, the reason, and the files it cites.

Decide:
- in_scope: true if any requirement in the list asks about what the planted problem affects (the kind of document or
  record, or the obligation it fails), whether or not a finding caught it.
- flagged:
  - For kind "defect": true if at least one finding that isn't Met identifies this specific problem: its reason states
    the problem or plainly rests on it. A finding that only cites the same document, or reports a different problem
    with it, doesn't count.
  - For kind "decoy", "extraction" or "expiring" (nothing is actually wrong at the check date): true if a finding
    treats it as a problem anyway. For example: relying on a superseded revision as current evidence, calling closed
    actions open, calling a current licence or certificate expired, missing or unreadable.
- findings: the ids of the findings that flag it (empty if none).
- reason: one sentence."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "in_scope": {"type": "boolean"},
        "flagged": {"type": "boolean"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["in_scope", "flagged", "findings", "reason"],
    "additionalProperties": False,
}


def load_defects() -> list[dict]:
    with DEFECTS.open(newline="") as f:
        return list(csv.DictReader(f))


def run_gap_check(api: str, document: str) -> dict:
    body = json.dumps({"document": document}).encode()
    req = urllib.request.Request(f"{api}/gaps", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=GAP_TIMEOUT_S) as r:
        return json.loads(r.read())


def finding_line(item: dict) -> str:
    files = sorted({c["file"] for c in item.get("citations") or []})
    condition = f" [condition: {item['condition']}]" if item.get("condition") else ""
    return (
        f"- {item['id']} | {item['status']} | applies: {item['applies']} | {item['requirement']}{condition}\n"
        f"  reason: {item['reason']}\n  cites: {', '.join(files) or 'nothing'}"
    )


def user_message(defect: dict, items: list[dict]) -> str:
    problem = (
        f"Planted problem {defect['id']} (kind: {defect['kind']}, expected status: {defect['expected_status']})\n"
        f"Document: {defect['file']} ({defect['document_number']}, {defect['title']})\n"
        f"Where: {defect['location']}\nWhat: {defect['note']}"
    )
    return problem + "\n\nFindings:\n" + "\n".join(finding_line(i) for i in items)


def judge_defect(chat, defect: dict, items: list[dict]) -> tuple[dict, object]:
    result = chat.complete(
        [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user_message(defect, items)}],
        schema=JUDGE_SCHEMA,
        schema_name="defect_check",
    )
    known = {i["id"]: i for i in items}
    found = [f for f in result.data["findings"] if f in known]
    flagged = bool(result.data["flagged"]) and bool(found)
    return {
        "id": defect["id"],
        "kind": defect["kind"],
        "area": defect["area"],
        "expected_status": defect["expected_status"],
        "in_scope": bool(result.data["in_scope"]),
        "flagged": flagged,
        "findings": found if flagged else [],
        "statuses": sorted({known[f]["status"] for f in found}) if flagged else [],
        "reason": result.data["reason"],
    }, result.usage


def outcome(row: dict) -> str:
    if row["kind"] in SHOULD_FLAG:
        if row["flagged"]:
            return "caught"
        return "missed" if row["in_scope"] else "out_of_scope"
    return "false_positive" if row["flagged"] else "correctly_left"


def summarise(rows: list[dict], items: list[dict]) -> dict:
    out = {k: sum(1 for r in rows if r["outcome"] == k) for k in OUTCOMES}
    matched = {f for r in rows if r["kind"] in SHOULD_FLAG for f in r["findings"]}
    unmatched = [i["id"] for i in items if i["status"] != "Met" and i["id"] not in matched]
    in_scope = [r for r in rows if r["kind"] in SHOULD_FLAG and r["in_scope"]]
    return {
        **out,
        "defects": sum(1 for r in rows if r["kind"] in SHOULD_FLAG),
        "in_scope_defects": len(in_scope),
        "passed": out["missed"] == 0 and out["false_positive"] == 0,
        "findings": len(items),
        "not_met": sum(1 for i in items if i["status"] != "Met"),
        "unmatched_not_met": len(unmatched),
        "unmatched_ids": unmatched,
    }


OUTCOMES = ("caught", "missed", "out_of_scope", "false_positive", "correctly_left")


def score(chat, report: dict, defects: list[dict]) -> tuple[list[dict], list]:
    items = report["items"]
    with ThreadPoolExecutor(WORKERS) as pool:
        replies = list(pool.map(lambda d: judge_defect(chat, d, items), defects))
    rows = [r | {"outcome": outcome(r)} for r, _ in replies]
    return rows, [u for _, u in replies]


def report_lines(rows: list[dict], summary: dict, items: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        found = f" -> {', '.join(r['findings'])} ({', '.join(r['statuses'])})" if r["findings"] else ""
        lines.append(f"{r['outcome'].upper():<15} {r['id']} [{r['kind']}, expected {r['expected_status']}]{found}")
        if r["outcome"] in ("missed", "false_positive", "out_of_scope"):
            lines.append(f"                {r['reason'][:160]}")
    by_id = {i["id"]: i for i in items}
    lines.append(
        f"\nDefects: {summary['caught']} caught, {summary['missed']} missed, {summary['out_of_scope']} out of scope "
        f"(of {summary['defects']}; {summary['in_scope_defects']} in scope). "
        f"Decoy, extraction and expiring rows: {summary['false_positive']} flagged, {summary['correctly_left']} left."
    )
    lines.append(f"Gate 2 {'PASSED' if summary['passed'] else 'NOT PASSED'}")
    lines.append(
        f"\n{summary['unmatched_not_met']} of {summary['not_met']} findings that aren't Met match no planted defect "
        "(a person decides: real gap or mistake):"
    )
    for i in summary["unmatched_ids"]:
        lines.append(f"  {i} {by_id[i]['status']} ({by_id[i]['applies']}): {by_id[i]['reason'][:110]}")
    return lines


def main(argv: list[str]) -> int:
    import llm
    from ingestion.config import SettingsError

    document = option(argv, "--document") if "--document" in argv else DEFAULT_DOCUMENT
    api = option(argv, "--api") if "--api" in argv else API
    try:
        chat = llm.chat_model()
    except SettingsError as e:
        print(e)
        return 1

    if "--report" in argv:
        source = ROOT / option(argv, "--report")
        report = json.loads(source.read_text())
    else:
        if not api_is_up(api):
            print(f"The API isn't answering at {api}. Start it first: dotnet run --project src/api/PackCheck.Api")
            return 1
        print(f"Running the gap check on {document} (minutes)...")
        report = run_gap_check(api, document)
        GAPS.mkdir(parents=True, exist_ok=True)
        source = GAPS / f"{document}.json"
        source.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        print(f"Gap report: {source.relative_to(ROOT)}")

    rows, usages = score(chat, report, load_defects())
    summary = summarise(rows, report["items"])
    print("\n".join(report_lines(rows, summary, report["items"])))

    if "--no-save" not in argv:
        git = git_state()
        commit = git["commit"] + ("-dirty" if git["dirty"] else "")
        out = results_path(dt.date.today().isoformat(), commit, f"gate2-{report['document']}")
        result = {
            "run": {
                "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                "git": git,
                "document": report["document"],
                "gap_report": str(source.relative_to(ROOT)),
                "check_date": report.get("checkDate"),
                "extraction": {"model": report.get("extractionModel"), "prompt": report.get("extractionPromptVersion")},
                "gap_models": sorted({i["usage"]["model"] for i in report["items"] if i["usage"].get("model")}),
                "gap_summary": report.get("summary"),
                "judge": chat.settings.deployment,
                "judge_tokens": {
                    "input": sum(u.input_tokens for u in usages),
                    "output": sum(u.output_tokens for u in usages),
                },
            },
            "summary": summary,
            "defects": rows,
            # Findings without the requirement text, which comes from a copyrighted document (REQ-4).
            "findings": [
                {k: i[k] for k in ("id", "category", "status", "applies", "reason")}
                | {"cites": sorted({c["file"] for c in i.get("citations") or []})}
                for i in report["items"]
            ],
        }
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print(f"\nResults: {out.relative_to(ROOT)}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
