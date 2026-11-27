"""Score POST /ask on the golden Q&A set (#36): answers, citations and "not found".

    uv run python eval/run_qa.py --gate1               # the fixed Gate 1 subset (20 questions)
    uv run python eval/run_qa.py --ids Q002,Q048       # chosen questions
    uv run python eval/run_qa.py --category date       # one category
    uv run python eval/run_qa.py --all                 # every question (79)
    uv run python eval/run_qa.py --gate1 --no-save     # score without writing a results file
    uv run python eval/run_qa.py --all --workers 2     # fewer questions at once (a model with a low rate limit)

The API must be running locally first (it reads the same .env):

    dotnet run --project src/api/PackCheck.Api

For each question it calls /ask and scores three things:

- answer: an LLM judge (the `llm` chat model) compares the answer with the
  expected facts in qa.jsonl: correct, partial or incorrect.
- citation: at least one citation points at a source file (or a byte-identical
  copy or a phone photo of it) and, for a PDF source, the right page.
- not found: an unanswerable question must come back "Not found in this pack.",
  and an answerable one must not.

A question passes when it's answered correctly with a right citation, or, for an
unanswerable one, declined. Gate 1 (#15) needs every Gate 1 question to pass.

Results go to eval/results/<date>-<commit>-<subset>.json: per-question detail
plus a summary, with the git commit, the model deployments and the check date,
so every run can be traced and compared (#26, #27).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "synthpack"))  # build.py, for the copies and photos in the pack

QA = ROOT / "eval" / "qa.jsonl"
RESULTS = ROOT / "eval" / "results"
API = "http://localhost:5080"
NOT_FOUND = "Not found in this pack."
WORKERS = 4
JUDGE_VERDICTS = ("correct", "partial", "incorrect")

JUDGE_SYSTEM = """You grade answers from a document Q&A system against an expected answer.

The expected answer lists the facts a correct answer must contain. Compare facts, not wording:
dates in any format, paraphrases and extra correct detail are fine.

- correct: every key fact in the expected answer is present, and nothing contradicts it.
- partial: the main point is right, but one or more key facts are missing. Nothing is wrong.
- incorrect: a fact is wrong or contradicts the expected answer, or the main point is missed.

List each missing key fact and each wrong statement briefly. Judge only against the expected
answer: don't use outside knowledge, and don't mark down extra detail unless it contradicts it."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(JUDGE_VERDICTS)},
        "missing": {"type": "array", "items": {"type": "string"}},
        "wrong": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "missing", "wrong", "reason"],
    "additionalProperties": False,
}


# --- Which file is which ---------------------------------------------------


def aliases() -> dict[str, tuple[str, int | None]]:
    """Cited file -> (the original file it duplicates, the page it shows or None for "same pages").

    Byte-identical copies keep the original's pages. A phone photo shows one page of the original.
    """
    import build

    _, docs = build.load_register()
    by_id = {d["id"]: d["file"] for d in docs}
    mess = build.load_mess()
    out: dict[str, tuple[str, int | None]] = {}
    for c in mess.get("copies", []):
        out[c["file"]] = (by_id[c["doc"]], None)
    for p in mess.get("photos", []):
        out[p["file"]] = (by_id[p["doc"]], p.get("page", 1))
    return out


def cites_source(citation: dict, source: dict, alias: dict[str, tuple[str, int | None]]) -> bool:
    """Does this citation point at this source: the right file (or a duplicate of it) and, for a PDF, the right page?"""
    original, photo_page = alias.get(citation["file"], (citation["file"], None))
    if original != source["file"]:
        return False
    if source.get("page") is None:  # Word and Excel sources are cited by section or sheet
        return True
    page = photo_page if photo_page is not None else citation.get("page")
    return page == source["page"]


# --- Scoring ---------------------------------------------------------------


def judge(chat, question: dict, answer: str) -> dict:
    """The judge's verdict on one answer: {verdict, missing, wrong, reason, usage}."""
    user = f"Question: {question['question']}\n\nExpected answer: {question['answer']}\n\nAnswer to grade: {answer}"
    result = chat.complete(
        [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}],
        schema=JUDGE_SCHEMA,
        schema_name="grade",
    )
    verdict = dict(result.data)
    if verdict.get("verdict") not in JUDGE_VERDICTS:
        verdict["verdict"] = "incorrect"
    u = result.usage
    return verdict | {"usage": {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens}}


def score(question: dict, response: dict, verdict: dict | None, alias: dict[str, tuple[str, int | None]]) -> dict:
    """Score one /ask response. `verdict` is the judge's, for an answerable question that was answered."""
    citations = response.get("citations") or []
    found = bool(response.get("found"))
    row: dict = {
        "found": found,
        "unverified_quotes": sum(not c.get("quoteVerified") for c in citations),
    }
    if not question["answerable"]:
        declined = not found and response.get("answer") == NOT_FOUND
        return row | {"outcome": "declined" if declined else "answered_unanswerable", "passed": declined}
    if not found:
        return row | {"outcome": "wrongly_declined", "passed": False, "sources_cited": 0, "right_citation": False}

    sources = question["sources"]
    cited = [s for s in sources if any(cites_source(c, s, alias) for c in citations)]
    retrieved = {r["file"] for r in response.get("retrieved") or []}
    retrieved_ok = any(alias.get(f, (f, None))[0] in {s["file"] for s in sources} for f in retrieved)
    right_citation = bool(cited)
    answer_verdict = (verdict or {}).get("verdict", "incorrect")
    passed = answer_verdict == "correct" and right_citation
    return row | {
        "outcome": answer_verdict,
        "passed": passed,
        "sources_cited": len(cited),
        "sources": len(sources),
        "right_citation": right_citation,
        "source_retrieved": retrieved_ok,
    }


def summarise(rows: list[dict]) -> dict:
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    outcomes = Counter(r["score"]["outcome"] for r in rows)
    ms = [r["response"]["usage"]["searchMs"] + r["response"]["usage"]["modelMs"] for r in rows if r.get("response")]
    usage = [r["response"]["usage"] for r in rows if r.get("response")]
    judge_usage = [r["judge"]["usage"] for r in rows if r.get("judge")]
    return {
        "questions": len(rows),
        "passed": sum(r["score"]["passed"] for r in rows),
        "answerable": {
            "n": len(answerable),
            "correct": outcomes["correct"],
            "partial": outcomes["partial"],
            "incorrect": outcomes["incorrect"],
            "wrongly_declined": outcomes["wrongly_declined"],
            "right_citation": sum(r["score"].get("right_citation", False) for r in answerable),
            "passed": sum(r["score"]["passed"] for r in answerable),
        },
        "unanswerable": {
            "n": len(unanswerable),
            "declined": outcomes["declined"],
            "answered": outcomes["answered_unanswerable"],
        },
        "unverified_quotes": sum(r["score"]["unverified_quotes"] for r in rows),
        "errors": sum(1 for r in rows if r.get("error")),
        "tokens": {
            "ask_input": sum(u["inputTokens"] for u in usage),
            "ask_output": sum(u["outputTokens"] for u in usage),
            "ask_reasoning": sum(u["reasoningTokens"] for u in usage),
            "judge_input": sum(u["input_tokens"] for u in judge_usage),
            "judge_output": sum(u["output_tokens"] for u in judge_usage),
        },
        "latency_ms": {"median": round(statistics.median(ms)) if ms else None, "max": max(ms) if ms else None},
    }


# --- Running ---------------------------------------------------------------


_token: dict = {}


def api_headers() -> dict[str, str]:
    """JSON headers, plus a bearer token when the API requires sign-in (AUTH-3): from `az login`, through the Azure CLI,
    which the API's app registration pre-authorises."""
    from ingestion.config import require

    require()  # loads .env
    headers = {"Content-Type": "application/json"}
    api_client = os.environ.get("ENTRA_API_CLIENT_ID", "").strip()
    if not api_client or "<" in api_client:
        return headers
    if not _token or _token["expires_on"] < time.time() + 300:
        # The Azure CLI itself, not azure-identity's AzureCliCredential, which turns a named scope into ".../.default".
        out = subprocess.run(
            ["az", "account", "get-access-token", "--scope", f"api://{api_client}/access_as_user", "-o", "json"],
            capture_output=True,
            text=True,
            check=False,
        )
        if out.returncode != 0:
            raise SystemExit(f"No API token from the Azure CLI (az login?): {out.stderr.strip()[:300]}")
        t = json.loads(out.stdout)
        _token.update(value=t["accessToken"], expires_on=int(t["expires_on"]))
    return headers | {"Authorization": f"Bearer {_token['value']}"}


def ask(api: str, question: str, timeout: int = 180) -> dict:
    req = urllib.request.Request(f"{api}/ask", data=json.dumps({"question": question}).encode(), headers=api_headers())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def api_is_up(api: str) -> bool:
    try:
        with urllib.request.urlopen(f"{api}/health", timeout=5) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def run_one(question: dict, api: str, chat, alias) -> dict:
    row = {k: question[k] for k in ("id", "category", "question", "answer", "answerable", "gate1")}
    try:
        response = ask(api, question["question"])
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        detail = e.read().decode()[:300] if isinstance(e, urllib.error.HTTPError) else str(e)
        failed = {"outcome": "error", "passed": False, "unverified_quotes": 0}
        return row | {"error": f"/ask failed: {detail}", "score": failed}
    verdict = None
    if question["answerable"] and response.get("found") and chat is not None:
        verdict = judge(chat, question, response["answer"])
    return row | {"response": response, "judge": verdict, "score": score(question, response, verdict, alias)}


def select(questions: list[dict], argv: list[str]) -> tuple[list[dict], str]:
    """The questions to run, and a short name for the subset."""
    if "--ids" in argv:
        ids = {i.strip() for i in option(argv, "--ids").split(",") if i.strip()}
        unknown = ids - {q["id"] for q in questions}
        if unknown:
            raise SystemExit(f"Unknown question ids: {', '.join(sorted(unknown))}")
        return [q for q in questions if q["id"] in ids], "ids"
    if "--category" in argv:
        cat = option(argv, "--category")
        chosen = [q for q in questions if q["category"] == cat]
        if not chosen:
            raise SystemExit(f"No questions in category {cat!r}")
        return chosen, cat
    if "--all" in argv:
        return questions, "all"
    return [q for q in questions if q["gate1"]], "gate1"


def option(argv: list[str], name: str) -> str:
    i = argv.index(name)
    if i + 1 >= len(argv):
        raise SystemExit(f"{name} needs a value")
    return argv[i + 1]


def git_state() -> dict:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()

    return {"commit": git("rev-parse", "--short", "HEAD"), "dirty": bool(git("status", "--porcelain"))}


def model_config(rows: list[dict]) -> dict:
    """The deployments behind this run, as configured and as /ask reported them."""
    from ingestion.config import require

    require()  # loads .env
    reported = (r["response"]["usage"]["model"] for r in rows if r.get("response"))
    seen = sorted({m for m in reported if m})
    return {
        "provider": os.environ.get("MODEL_PROVIDER") or "azure-openai",
        "chat_deployment": os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT"),
        "embedding_deployment": os.environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT"),
        "embedding_dimensions": os.environ.get("AZURE_OPENAI_EMBEDDING_DIMENSIONS"),
        "judge_deployment": os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT"),
        "models_reported_by_ask": seen,
    }


def results_path(date: str, commit: str, subset: str) -> Path:
    path = RESULTS / f"{date}-{commit or 'nogit'}-{subset}.json"
    n = 2
    while path.exists():
        path = RESULTS / f"{date}-{commit or 'nogit'}-{subset}-{n}.json"
        n += 1
    return path


def report(rows: list[dict], summary: dict) -> None:
    for r in rows:
        s = r["score"]
        mark = "PASS" if s["passed"] else "FAIL"
        detail = s["outcome"]
        if r["answerable"] and "right_citation" in s:
            detail += f", citation {'ok' if s['right_citation'] else 'wrong'}"
            if not s["right_citation"] and not s.get("source_retrieved"):
                detail += " (source not retrieved)"
        if s.get("unverified_quotes"):
            detail += f", {s['unverified_quotes']} unverified quote(s)"
        print(f"{mark}  {r['id']} [{r['category']}] {detail}")
        if not s["passed"]:
            if r.get("error"):
                print(f"      {r['error']}")
            elif r.get("response"):
                print(f"      expected: {r['answer']}")
                print(f"      got:      {r['response']['answer']}")
                j = r.get("judge") or {}
                for m in j.get("missing", []):
                    print(f"      missing:  {m}")
                for w in j.get("wrong", []):
                    print(f"      wrong:    {w}")
    a, u, t = summary["answerable"], summary["unanswerable"], summary["tokens"]
    print(f"\nPassed {summary['passed']}/{summary['questions']}")
    print(
        f"  answerable {a['n']}: {a['correct']} correct, {a['partial']} partial, {a['incorrect']} incorrect, "
        f"{a['wrongly_declined']} wrongly declined; right citation {a['right_citation']}/{a['n']}"
    )
    print(f"  unanswerable {u['n']}: {u['declined']} declined, {u['answered']} answered")
    print(f"  unverified quotes {summary['unverified_quotes']}, errors {summary['errors']}")
    lat = summary["latency_ms"]
    print(
        f"  tokens: /ask {t['ask_input']} in, {t['ask_output']} out ({t['ask_reasoning']} reasoning); "
        f"judge {t['judge_input']} in, {t['judge_output']} out. Latency median {lat['median']} ms, max {lat['max']} ms"
    )


def main(argv: list[str]) -> int:
    from llm import chat_model

    api = option(argv, "--api") if "--api" in argv else API
    if not api_is_up(api):
        print(f"The API isn't answering at {api}. Start it first: dotnet run --project src/api/PackCheck.Api")
        return 1
    questions, subset = select([json.loads(line) for line in QA.open()], argv)
    chat = None if "--no-judge" in argv else chat_model()
    alias = aliases()
    print(f"Running {len(questions)} questions ({subset}) against {api}\n")
    workers = int(option(argv, "--workers")) if "--workers" in argv else WORKERS
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(lambda q: run_one(q, api, chat, alias), questions))

    summary = summarise(rows)
    report(rows, summary)
    if "--no-save" not in argv:
        now = dt.datetime.now(dt.UTC)
        git = git_state()
        result = {
            "run": {
                "at": now.isoformat(timespec="seconds"),
                "subset": subset,
                "question_ids": [q["id"] for q in questions],
                "api": api,
                "git": git,
                "check_date": next((r["response"]["checkDate"] for r in rows if r.get("response")), None),
                "models": model_config(rows),
                "judged": chat is not None,
            },
            "summary": summary,
            "questions": rows,
        }
        path = results_path(now.date().isoformat(), git["commit"] + ("-dirty" if git["dirty"] else ""), subset)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print(f"\nResults: {path.relative_to(ROOT)}")
    return 0 if summary["passed"] == summary["questions"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
