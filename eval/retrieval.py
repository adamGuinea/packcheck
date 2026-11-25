"""Retrieval recall on the test set (#12): does search put the evidence in the top k?

    uv run python eval/retrieval.py                  # all answerable questions, k=5
    uv run python eval/retrieval.py --gate1 --misses # the Gate 1 subset, listing what was missed
    uv run python eval/retrieval.py --current        # search current revisions only
    uv run python eval/retrieval.py --mode keyword   # keyword | vector | hybrid (default)
    uv run python eval/retrieval.py --compare        # all three modes side by side

For each answerable question in eval/qa.jsonl, runs the question through
`ingestion.search` and checks the top k chunks against its evidence strings.
An evidence string is found when a retrieved chunk of the right file contains
it. A byte-identical copy or a phone photo of that file counts as the right
file too: citing a duplicate is correct (eval/README.md).

- recall@k: the share of a question's evidence strings found, averaged over questions
- hit@k: the share of questions with at least one evidence string found

Unanswerable questions have no evidence, so they are skipped here; the
'not found' check belongs to the answer scoring (#36).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "synthpack"))  # build.py, for the phone photos in the pack

from ingestion.parse import flat  # noqa: E402
from ingestion.search import CURRENT, DEFAULT_MODE, MODES, client, option, question_vectors, search  # noqa: E402

QA = ROOT / "eval" / "qa.jsonl"


def photo_twins() -> dict[str, set[str]]:
    """File name -> phone photos of it, and photo -> the file it shows."""
    import build

    _, docs = build.load_register()
    by_id = {d["id"]: d["file"] for d in docs}
    twins: dict[str, set[str]] = defaultdict(set)
    for p in build.load_mess()["photos"]:
        twins[by_id[p["doc"]]].add(p["file"])
        twins[p["file"]].add(by_id[p["doc"]])
    return twins


def score(question: dict, results: list[dict], twins: dict[str, set[str]]) -> tuple[int, int]:
    """(evidence strings found, evidence strings expected) for one question."""
    found = expected = 0
    for source in question["sources"]:
        right = {source["file"], *twins.get(source["file"], ())}
        texts = [flat(r["content"]) for r in results if right & {r["file"], *(r["copies"] or [])}]
        for e in source["evidence"]:
            expected += 1
            found += any(flat(e) in t for t in texts)
    return found, expected


def run(search_client, questions, vectors, twins, k, filter, mode):
    rows = []
    for q, v in zip(questions, vectors, strict=True):
        results = search(search_client, q["question"], top=k, filter=filter, mode=mode, vector=v)
        found, expected = score(q, results, twins)
        rows.append((q, found, expected, results))
    return rows


def summary(rows) -> dict[str, tuple[int, float, float]]:
    """Category -> (questions, recall@k, hit@k), with "all" last."""
    by_cat: dict[str, list[tuple[float, bool]]] = defaultdict(list)
    for q, found, expected, _ in rows:
        by_cat[q["category"]].append((found / expected, found > 0))
        by_cat["all"].append((found / expected, found > 0))
    return {
        cat: (len(v), sum(r for r, _ in v) / len(v), sum(h for _, h in v) / len(v))
        for cat in sorted(by_cat, key=lambda c: (c == "all", c))
        for v in [by_cat[cat]]
    }


def main(argv: list[str]) -> int:
    k = int(option(argv, "--k") or 5)
    filter = CURRENT if "--current" in argv else None
    modes = list(MODES) if "--compare" in argv else [option(argv, "--mode") or DEFAULT_MODE]
    if set(modes) - set(MODES):
        print(f"--mode must be one of {', '.join(MODES)}")
        return 1
    questions = [json.loads(line) for line in QA.open()]
    questions = [q for q in questions if q["answerable"] and (q["gate1"] or "--gate1" not in argv)]

    search_client, twins = client(), photo_twins()
    needs_vectors = any(m != "keyword" for m in modes)
    vectors = question_vectors([q["question"] for q in questions]) if needs_vectors else [None] * len(questions)
    results = {m: run(search_client, questions, vectors, twins, k, filter, m) for m in modes}

    subset = "Gate 1 subset" if "--gate1" in argv else "all answerable"
    revisions = "current revisions only" if filter else "all revisions"
    print(f"Retrieval on {len(questions)} questions ({subset}), k={k}, {revisions}\n")
    sums = {m: summary(rows) for m, rows in results.items()}
    header = f"{'category':<12} {'n':>3}" + "".join(f" {m + ' recall/hit':>20}" for m in modes)
    print(header)
    for cat, (n, _, _) in sums[modes[0]].items():
        cells = "".join(f" {sums[m][cat][1]:>13.2f} / {sums[m][cat][2]:.2f}" for m in modes)
        print(f"{cat:<12} {n:>3}{cells}")
    rows = results[modes[-1]]

    if "--misses" in argv:
        print(f"\nQuestions with evidence missing from the top {k} ({modes[-1]})")
        for q, found, expected, results in rows:
            if found < expected:
                got = ", ".join(f"{r['file']} p{r['page']}" for r in results[:3])
                want = ", ".join(sorted({s["file"] for s in q["sources"]}))
                print(f"  {q['id']} {found}/{expected}  {q['question'][:70]}")
                print(f"       want: {want}\n       got:  {got}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
