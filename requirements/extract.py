"""Turn a principal contractor's HSE document into a checklist of requirements (#16).

    uv run python -m requirements                      # both principal documents
    uv run python -m requirements qh-hs-gui-001        # one, by its id in data/public/sources.yaml
    uv run python -m requirements --force              # extract again, even if a result exists

The document is parsed with Document Intelligence (cached, like the pack), then
read a few pages at a time by the chat model, which returns one item per
obligation against a strict JSON schema. Each item carries a quote from the
page; the code checks the quote is really there and takes the page number from
where it's found. The result goes to data/cache/requirements/<id>.json. It
quotes a copyrighted document, so it isn't committed (REQ-4).
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import yaml

from ingestion.chunk import page_texts as raw_pages
from ingestion.config import ROOT, Settings, SettingsError, credential
from ingestion.parse import cache_path, flat, parse_file

PUBLIC = ROOT / "data" / "public"
OUT = ROOT / "data" / "cache" / "requirements"
PROMPT_VERSION = 4
WINDOW = 3  # pages read per model call, plus the pages either side for context
WORKERS = 4

# The two principal documents (docs/supplier-profile.md, REQ-2), and the prefix for their requirement ids.
PRINCIPALS = {"qh-hs-gui-001": "QH", "minres-isolation": "MR-ISO"}

# The defect areas in eval/defects.csv, so the gap checker (#18) can line requirements up with planted defects,
# plus the areas a principal asks about that the pack has no planted defect for.
CATEGORIES = [
    "Insurance – public liability",
    "Insurance – workers' compensation",
    "Insurance – motor vehicle and plant",
    "HSE policy and leadership",
    "Safety management system",
    "Safe work method statements",
    "Isolation and stored energy",
    "Permits to work",
    "Plant and vehicle inspections",
    "Hazardous chemicals",
    "Incident management",
    "Emergency preparedness",
    "First aid",
    "Training and competency",
    "Licences – high risk work",
    "Consultation",
    "Audit and review",
    "Fitness for work",
    "Environment",
    "Heavy vehicles and transport",
    "Past performance",
    "Other",
]

SYSTEM = """You turn a principal contractor's health, safety and environment document into a checklist of the
requirements a supplier must meet. A reviewer will later check the supplier's document pack against each item, so
each item must be one thing that documents could show is met or not.

What counts as an item: something the supplier's documents could show. That means its policies, procedures, plans,
registers, records, certificates, licences, training and competency records, the equipment it supplies, and the
commitments it makes. A questionnaire asks for these directly. A procedure written for the principal's own sites
describes how the work is done, step by step. Don't list those steps. Ask what the supplier must have in order to work
to them, and make that the item:
- Steps for how a job is done on the day (sign the permit, fill in every field on the tag, keep the key, observe each
  worker place their lock) belong to one item: the supplier's own procedure, or its commitment to follow the
  principal's procedure. Name the main things the steps require, briefly, in that item's text ("Have a documented
  isolation procedure that covers personal danger locks and tags, group isolation under a permit, and testing for zero
  energy before work starts.").
- Training, assessment or authorisation a role must hold before doing the work is its own item.
- Equipment the supplier's workers must bring or use (personal locks and tags, lock boxes, test equipment) is its own
  item.
- A record that must be made and kept (registers, signed permits, test results) is its own item.
Expect a few items per section of a procedure, not one per sentence.

Rules:
- One item per obligation. Split a sentence, question or table row that asks for several separate things (have a
  system for X, and train drivers in X) into separate items. Keep alternatives together as one item ("public liability
  and/or professional indemnity insurance").
- Examples of evidence ("E.g. copy of a policy signed by senior management", "examples of completed permits") are
  evidence for an item, not items of their own: put them in the item's evidence.
- A questionnaire question is a requirement: "Does your company have a written health and safety policy?" becomes
  "Have a written health and safety policy."
- Write each item as an instruction to the supplier that makes sense on its own: name the thing, never "this" or
  "it". Use the document's own terms. Don't add anything the page doesn't state.
- Include obligations on the supplier, the supplier's workers, contractors, or everyone working on the principal's
  sites (which includes the supplier's workers). Leave out duties that only the principal's own staff and roles carry,
  the principal's internal steps (its assessment, approvals, records), how to submit an application, definitions,
  and background.
- section: the heading of the part of the document the item is under, as the document writes it
  ("Section 2 - Health and Safety System Questions", "6.3 Personal danger locks"). Empty if there is none.
- condition: when the item itself says it applies only in some cases ("where applicable", only if the supplier
  operates heavy vehicles or provides plant operators, a category named in the same row), say when, in a few words.
  Otherwise an empty string. Don't carry over conditions stated elsewhere in the document, such as which category
  of contractor answers which section: those are recorded once, against the section.
- evidence: the kinds of document that would show the item is met. Use the examples the page gives when it gives
  them; otherwise what would normally show it.
- quote: exact words copied from the page that state the requirement, 5 to 30 words, in the same order.
- page: the page the quote is on.
- An item belongs to the page where it starts. Take only items that start on a page marked TARGET, and use the
  CONTEXT pages to read text that runs across a page break. An item that starts on the CONTEXT page before the targets
  was taken in the previous reading: leave it out, even if it continues onto a target page. An item that starts on the
  last target page and continues onto the CONTEXT page after: take it, whole.
- If the target pages state no requirements, return an empty list."""

SCHEMA = {
    "type": "object",
    "properties": {
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "the requirement, as an instruction to the supplier"},
                    "section": {"type": "string", "description": "the heading it's under, or empty"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "condition": {"type": "string", "description": "when it applies, or empty if always"},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                    "quote": {"type": "string", "description": "exact words from the page"},
                    "page": {"type": "integer"},
                },
                "required": ["text", "section", "category", "condition", "evidence", "quote", "page"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["requirements"],
    "additionalProperties": False,
}

COMMENT = re.compile(r"<!--.*?-->", re.S)
FIGURE = re.compile(r"</?figure>")


def load_source(source_id: str) -> dict:
    for s in yaml.safe_load((PUBLIC / "sources.yaml").read_text())["sources"]:
        if s["id"] == source_id:
            return s
    raise SystemExit(f"No source {source_id!r} in data/public/sources.yaml")


def page_texts(result: dict) -> list[tuple[int, str]]:
    """(page number, text) for each page, without Document Intelligence's header, footer and page-number comments."""
    return [(n, FIGURE.sub("", COMMENT.sub("", text)).strip()) for n, text in raw_pages(result)]


Page = tuple[int, str]


@dataclass(frozen=True)
class Window:
    """Pages read in one model call: the targets, and the page either side for text that runs across a break."""

    before: Page | None
    targets: list[Page]
    after: Page | None

    def pages(self) -> list[Page]:
        return [p for p in (self.before, *self.targets, self.after) if p]


def windows(pages: list[Page], size: int = WINDOW) -> list[Window]:
    return [
        Window(pages[i - 1] if i else None, pages[i : i + size], pages[i + size] if i + size < len(pages) else None)
        for i in range(0, len(pages), size)
    ]


def user_message(source: dict, w: Window) -> str:
    parts = [f"Document: {source['title']} ({source['publisher']})"]
    if w.before:
        parts.append(f"=== CONTEXT page {w.before[0]} (before) ===\n{w.before[1]}")
    parts += [f"=== TARGET page {n} ===\n{text}" for n, text in w.targets]
    if w.after:
        parts.append(f"=== CONTEXT page {w.after[0]} (after) ===\n{w.after[1]}")
    return "\n\n".join(parts)


def locate(quote: str, pages: list[Page]) -> int | None:
    """The page the quote is on, or the first of two pages it runs across. None if it isn't in the document."""
    q = flat(quote)
    if not q:
        return None
    flats = [(n, flat(t)) for n, t in pages]
    for n, t in flats:
        if q in t:
            return n
    for (n, a), (_, b) in itertools.pairwise(flats):
        if q in a + b:
            return n
    return None


def check(items: list[dict], w: Window) -> tuple[list[dict], int]:
    """Verify each quote against the window and take the page from where it's found.

    An item whose quote is on the page before the targets belongs to the previous window, so it's dropped (REQ-5).
    Returns the items kept and how many were dropped.
    """
    kept, dropped = [], 0
    for item in items:
        found = locate(item["quote"], w.pages())
        if w.before and found == w.before[0]:
            dropped += 1
            continue
        kept.append(item | {"page": found or item["page"], "quote_verified": found is not None})
    return kept, dropped


def unique(items: list[dict]) -> list[dict]:
    """Drop exact repeats: the same requirement text on the same page."""
    out, seen = [], set()
    for item in items:
        key = (flat(item["text"]), item["page"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def number(items: list[dict], prefix: str) -> list[dict]:
    """Ids in page order, model order within a page: QH-001, QH-002, ..."""
    ordered = sorted(enumerate(items), key=lambda p: (p[1]["page"], p[0]))
    return [{"id": f"{prefix}-{i:03d}", **item} for i, (_, item) in enumerate(ordered, 1)]


def extract(chat, source: dict, pages: list[Page], prefix: str) -> tuple[list[dict], int, list]:
    """Requirements from every window, checked and numbered; how many were dropped as the previous window's; usage."""

    def one(w: Window):
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(source, w)}]
        result = chat.complete(messages, schema=SCHEMA, schema_name="requirements")
        kept, dropped = check(result.data["requirements"], w)
        return kept, dropped, result.usage

    with ThreadPoolExecutor(WORKERS) as pool:
        replies = list(pool.map(one, windows(pages)))
    items = unique([item for kept, _, _ in replies for item in kept])
    return number(items, prefix), sum(d for _, d, _ in replies), [u for _, _, u in replies]


def summary(requirements: list[dict], dropped: int = 0) -> dict:
    by_category: dict[str, int] = {}
    for r in requirements:
        by_category[r["category"]] = by_category.get(r["category"], 0) + 1
    return {
        "requirements": len(requirements),
        "conditional": sum(1 for r in requirements if r["condition"]),
        "unverified_quotes": sum(1 for r in requirements if not r["quote_verified"]),
        "dropped_as_previous_window": dropped,
        "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
    }


def run(source_id: str, chat, di_client, di_model: str, force: bool) -> Path | None:
    out = OUT / f"{source_id}.json"
    if out.exists() and not force:
        print(f"{source_id}: already extracted ({out.relative_to(ROOT)}); --force to redo")
        return out
    source = load_source(source_id)
    path = PUBLIC / source["file"]
    if not path.exists():
        print(f"{source_id}: {path.relative_to(ROOT)} is missing. Run: uv run python tools/fetch_public.py")
        return None
    parsed = parse_file(di_client, path, di_model, force=False)
    if parsed["status"] != "ok":
        print(f"{source_id}: parsing failed: {parsed['error']}")
        return None
    result = json.loads(cache_path(parsed["sha256"], di_model).read_text())["result"]
    pages = page_texts(result)
    requirements, dropped, usages = extract(chat, source, pages, PRINCIPALS.get(source_id, source_id.upper()))
    stats = summary(requirements, dropped)
    doc = {
        "source": {k: source[k] for k in ("id", "title", "publisher", "file", "url")} | {"sha256": parsed["sha256"]},
        "pages": len(pages),
        "model": chat.settings.deployment,
        "prompt_version": PROMPT_VERSION,
        "extracted_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "usage": {
            "calls": len(usages),
            "input_tokens": sum(u.input_tokens for u in usages),
            "output_tokens": sum(u.output_tokens for u in usages),
            "parse_billed": parsed["billed"],
        },
        "summary": stats,
        "requirements": requirements,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    print(
        f"{source_id}: {stats['requirements']} requirements from {len(pages)} pages "
        f"({stats['conditional']} conditional, {stats['unverified_quotes']} unverified quotes, "
        f"{dropped} left to the previous window); "
        f"{doc['usage']['input_tokens']} in, {doc['usage']['output_tokens']} out"
        + ("; parsed now" if parsed["billed"] else "")
    )
    for category, n in stats["by_category"].items():
        print(f"    {n:>3}  {category}")
    print(f"    -> {out.relative_to(ROOT)}")
    return out


def main(argv: list[str]) -> int:
    from azure.ai.documentintelligence import DocumentIntelligenceClient

    import llm

    force = "--force" in argv
    ids = [a for a in argv if not a.startswith("--")] or list(PRINCIPALS)
    try:
        settings = Settings.load()
        chat = llm.chat_model()
    except SettingsError as e:
        print(e)
        return 1
    di = DocumentIntelligenceClient(settings.document_intelligence_endpoint, credential())
    done = [run(i, chat, di, settings.document_intelligence_model, force) for i in ids]
    return 0 if all(done) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
