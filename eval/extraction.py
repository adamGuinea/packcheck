"""Score requirement extraction (#16) against the hand-made lists in eval/requirements/ (#17).

    uv run python eval/extraction.py                                  # both principal documents
    uv run python eval/extraction.py qh-hs-gui-001                    # one
    uv run python eval/extraction.py qh-hs-gui-001 --extracted <path>  # score a saved extraction
    uv run python eval/extraction.py --judge grok-4-1-fast-reasoning  # a different judge model
    uv run python eval/extraction.py --no-save

For each page of the hand-made list, a judge model sees that page's hand-made
requirements and every extracted item, and says for each hand-made one whether
the extracted items state it: found, partial or missing (EX-2). From that:

- recall: hand-made requirements found (and found or partial) out of all of them
- unmatched: extracted items no hand-made requirement was matched to. These are
  finer detail, requirements the hand-made list left out, or things that aren't
  requirements; they're listed for a person to look at.

Results go to eval/results/<date>-<commit>-extraction-<document>-<extraction model>.json.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from run_qa import ROOT, git_state, option, results_path

HAND = ROOT / "eval" / "requirements"
EXTRACTED = ROOT / "data" / "cache" / "requirements"
DOCUMENTS = ["qh-hs-gui-001", "minres-isolation"]
VERDICTS = ("found", "partial", "missing")
WORKERS = 2  # every call carries the whole extraction; more at once hits grok-4.7's rate limit

JUDGE_SYSTEM = """You check a requirement extractor's output against a hand-made list of a principal contractor's
requirements. For each hand-made requirement you're given, decide whether the extracted items state it.
Each extracted item has its text and the evidence it expects: take both into account.

- found: one or more extracted items state the requirement's main point. The wording may differ. An item that also
  covers more is fine, and several items that together cover it count.
- partial: the extracted items cover only part of it (for example a requirement to have a system and to train drivers
  in it, where only the system appears), or state it only vaguely.
- missing: no extracted item states it.

Judge by meaning, not wording. Don't count an item that only mentions the same topic without stating the obligation.
In matched, list every extracted item that states the requirement or any part of it, not only the best one (empty
when missing). Give a short reason."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "the hand-made requirement's id"},
                    "verdict": {"type": "string", "enum": list(VERDICTS)},
                    "matched": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string"},
                },
                "required": ["id", "verdict", "matched", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


def load_hand(document: str) -> list[dict]:
    return yaml.safe_load((HAND / f"{document}.yaml").read_text())["requirements"]


def by_page(hand: list[dict]) -> list[list[dict]]:
    """The hand-made requirements grouped by page, one group per judge call."""
    pages: dict[int, list[dict]] = {}
    for h in hand:
        pages.setdefault(h["page"], []).append(h)
    return [pages[p] for p in sorted(pages)]


def user_message(group: list[dict], extracted: list[dict]) -> str:
    hand = "\n".join(f"- {h['id']} (page {h['page']}): {h['requirement']}" for h in group)
    items = "\n".join(
        f"- {e['id']} (page {e['page']}): {e['text']}"
        + (f" Evidence: {'; '.join(e['evidence'])}." if e.get("evidence") else "")
        for e in extracted
    )
    return f"Hand-made requirements to check:\n{hand}\n\nExtracted items:\n{items}"


def judge_group(chat, group: list[dict], extracted: list[dict]) -> tuple[list[dict], object]:
    """The judge's verdict for each hand-made requirement in the group, keeping only known ids."""
    result = chat.complete(
        [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user_message(group, extracted)}],
        schema=JUDGE_SCHEMA,
        schema_name="matches",
    )
    known = {e["id"] for e in extracted}
    got = {r["id"]: r for r in result.data["results"]}
    out = []
    for h in group:
        r = got.get(h["id"])
        if r is None or r["verdict"] not in VERDICTS:
            r = {"id": h["id"], "verdict": "missing", "matched": [], "reason": "no verdict from the judge"}
        matched = [m for m in r["matched"] if m in known]
        verdict = r["verdict"] if matched or r["verdict"] == "missing" else "missing"
        out.append({"id": h["id"], "verdict": verdict, "matched": matched, "reason": r["reason"]})
    return out, result.usage


def summarise(hand: list[dict], verdicts: list[dict], extracted: list[dict]) -> dict:
    n = len(hand)
    counts = {v: sum(1 for r in verdicts if r["verdict"] == v) for v in VERDICTS}
    used = {m for r in verdicts for m in r["matched"]}
    unmatched = [e["id"] for e in extracted if e["id"] not in used]
    return {
        "hand_made": n,
        "extracted": len(extracted),
        **counts,
        "recall": round(counts["found"] / n, 3) if n else None,
        "recall_with_partial": round((counts["found"] + counts["partial"]) / n, 3) if n else None,
        "unmatched_extracted": len(unmatched),
        "unmatched_ids": unmatched,
    }


def run(document: str, extracted_path: Path, chat) -> dict:
    hand = load_hand(document)
    doc = json.loads(extracted_path.read_text())
    extracted = doc["requirements"]
    with ThreadPoolExecutor(WORKERS) as pool:
        replies = list(pool.map(lambda g: judge_group(chat, g, extracted), by_page(hand)))
    verdicts = [v for vs, _ in replies for v in vs]
    usages = [u for _, u in replies]
    return {
        "document": document,
        "extracted_file": str(extracted_path.relative_to(ROOT)),
        "extraction": {k: doc.get(k) for k in ("model", "prompt_version", "extracted_at")},
        "judge": chat.settings.deployment,
        "usage": {
            "calls": len(usages),
            "input_tokens": sum(u.input_tokens for u in usages),
            "output_tokens": sum(u.output_tokens for u in usages),
        },
        "summary": summarise(hand, verdicts, extracted),
        "verdicts": verdicts,
    }


def report(result: dict, hand: list[dict], extracted: list[dict]) -> None:
    s = result["summary"]
    text = {h["id"]: h["requirement"] for h in hand}
    print(f"\n{result['document']} ({result['extraction']['model']}, prompt v{result['extraction']['prompt_version']})")
    for v in result["verdicts"]:
        if v["verdict"] != "found":
            print(f"  {v['verdict'].upper():<8} {v['id']}: {text[v['id']][:90]}")
            print(f"           {v['reason'][:150]}")
    print(
        f"  Recall {s['found']}/{s['hand_made']} found ({s['recall']:.0%}), "
        f"{s['found'] + s['partial']}/{s['hand_made']} with partial ({s['recall_with_partial']:.0%}); "
        f"{s['unmatched_extracted']} of {s['extracted']} extracted items matched nothing"
    )
    items = {e["id"]: e for e in extracted}
    for i in s["unmatched_ids"]:
        print(f"    unmatched {i} (p{items[i]['page']}): {items[i]['text'][:100]}")


def main(argv: list[str]) -> int:
    import llm
    from ingestion.config import SettingsError

    if "--judge" in argv:
        os.environ["AZURE_OPENAI_CHAT_DEPLOYMENT"] = option(argv, "--judge")
    values = {option(argv, o) for o in ("--extracted", "--judge") if o in argv}
    documents = [a for a in argv if not a.startswith("--") and a not in values] or DOCUMENTS
    if "--extracted" in argv and len(documents) != 1:
        raise SystemExit("--extracted needs exactly one document")
    try:
        chat = llm.chat_model()
    except SettingsError as e:
        print(e)
        return 1

    git = git_state()
    date = dt.date.today().isoformat()
    for document in documents:
        path = ROOT / option(argv, "--extracted") if "--extracted" in argv else EXTRACTED / f"{document}.json"
        if not path.exists():
            print(f"{document}: no extraction at {path.relative_to(ROOT)}. Run: uv run python -m requirements")
            return 1
        result = run(document, path, chat) | {"git": git, "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}
        report(result, load_hand(document), json.loads(path.read_text())["requirements"])
        if "--no-save" not in argv:
            commit = git["commit"] + ("-dirty" if git["dirty"] else "")
            out = results_path(date, commit, f"extraction-{document}-{result['extraction']['model']}")
            out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            print(f"  Results: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
