"""Parse the supplier pack with Azure AI Document Intelligence (#10).

    uv run python -m ingestion.parse                  # parse what isn't cached yet
    uv run python -m ingestion.parse --only "WorkCover COC.pdf"
    uv run python -m ingestion.parse --force          # re-parse everything (re-bills every page)

Uses the layout model with Markdown output, so pages, headings and tables are
kept, and scans and photos go through OCR. Each result is cached in
data/cache/parsed/ under the file's SHA-256, so an unchanged file is never
parsed (or billed) twice. data/cache/parsed/manifest.json summarises the run.

The report flags documents that failed, have little text per page, or have
low OCR confidence. For the scans, it also checks that the evidence the test
set expects (eval/qa.jsonl, eval/defects.csv) survived OCR.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ingestion.config import CACHE_DIR, ROOT, Settings, SettingsError, credential, pack_files

CONTENT_FORMAT = "markdown"
CACHE_VERSION = 1
LITTLE_TEXT_CHARS_PER_PAGE = 150
LOW_CONFIDENCE = 0.90  # mean word confidence below this is worth a look
WORKERS = 4


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cache_path(digest: str, model: str) -> Path:
    return CACHE_DIR / f"{digest[:20]}-{model}-{CONTENT_FORMAT}-v{CACHE_VERSION}.json"


def analyse(client, data: bytes, model: str) -> dict:
    from azure.ai.documentintelligence.models import AnalyzeDocumentRequest, DocumentContentFormat

    poller = client.begin_analyze_document(
        model, AnalyzeDocumentRequest(bytes_source=data), output_content_format=DocumentContentFormat.MARKDOWN
    )
    return poller.result().as_dict()


def summarise(result: dict) -> dict:
    pages = result.get("pages") or []
    words = [w for p in pages for w in (p.get("words") or [])]
    conf = [w["confidence"] for w in words if "confidence" in w]
    content = result.get("content") or ""
    n = max(1, len(pages))
    return {
        "pages": len(pages),
        "chars": len(content),
        "chars_per_page": round(len(content) / n),
        "tables": len(result.get("tables") or []),
        "words": len(words),
        "mean_confidence": round(sum(conf) / len(conf), 3) if conf else None,
        "low_confidence_words": sum(c < 0.8 for c in conf),
    }


def flags(summary: dict) -> list[str]:
    out = []
    if summary["chars_per_page"] < LITTLE_TEXT_CHARS_PER_PAGE:
        out.append("little text")
    if summary["mean_confidence"] is not None and summary["mean_confidence"] < LOW_CONFIDENCE:
        out.append("low OCR confidence")
    return out


DASHES = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"})


def flat(s: str) -> str:
    """Compare text the way OCR output varies: ignore whitespace and case, and treat every dash as a hyphen."""
    return re.sub(r"\s+", "", s.translate(DASHES)).lower()


def expected_ocr_evidence() -> dict[str, set[str]]:
    """File name -> evidence strings the test set expects from that scanned file."""
    out: dict[str, set[str]] = {}
    qa = ROOT / "eval" / "qa.jsonl"
    if qa.exists():
        for line in qa.open():
            for s in json.loads(line).get("sources", []):
                if s.get("ocr"):
                    out.setdefault(s["file"], set()).update(s["evidence"])
    defects = ROOT / "eval" / "defects.csv"
    if defects.exists():
        for row in csv.DictReader(defects.open()):
            if row.get("ocr") == "yes" and row.get("evidence"):
                out.setdefault(row["file"], set()).add(row["evidence"])
    return out


def ocr_check(content: str, evidence: set[str]) -> tuple[int, list[str]]:
    text = flat(content)
    missing = sorted(e for e in evidence if flat(e) not in text)
    return len(evidence) - len(missing), missing


def parse_file(client, path: Path, model: str, force: bool) -> dict:
    data = path.read_bytes()
    digest = sha256(data)
    cached = cache_path(digest, model)
    entry = {"file": path.name, "sha256": digest, "cache": cached.name, "billed": False}
    if cached.exists() and not force:
        result = json.loads(cached.read_text())["result"]
    else:
        try:
            result = analyse(client, data, model)
        except Exception as e:  # HTTP, auth or service errors: record and carry on
            return entry | {"status": "failed", "error": f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"}
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(
            json.dumps(
                {
                    "file": path.name,
                    "sha256": digest,
                    "model": model,
                    "content_format": CONTENT_FORMAT,
                    "parsed_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                    "result": result,
                }
            )
        )
        entry["billed"] = True
    summary = summarise(result)
    return entry | {"status": "ok", **summary, "flags": flags(summary), "content": result.get("content") or ""}


def main(argv: list[str]) -> int:
    from azure.ai.documentintelligence import DocumentIntelligenceClient

    force = "--force" in argv
    only = {argv[i + 1] for i, a in enumerate(argv) if a == "--only" and i + 1 < len(argv)}
    try:
        settings = Settings.load()
    except SettingsError as e:
        print(e)
        return 1

    files = [p for p in pack_files() if not only or p.name in only]
    if only - {p.name for p in files}:
        print(f"Not in the pack: {', '.join(sorted(only - {p.name for p in files}))}")
        return 1
    client = DocumentIntelligenceClient(settings.document_intelligence_endpoint, credential())
    model = settings.document_intelligence_model
    # Byte-identical files (duplicates in the pack) are parsed once; the rest then hit the cache.
    first: dict[str, Path] = {}
    for p in files:
        first.setdefault(sha256(p.read_bytes()), p)
    with ThreadPoolExecutor(WORKERS) as pool:
        done = {
            p: e
            for p, e in zip(
                first.values(), pool.map(lambda p: parse_file(client, p, model, force), first.values()), strict=True
            )
        }
    entries = [done.get(p) or parse_file(client, p, model, force=False) for p in files]

    evidence = expected_ocr_evidence()
    print(f"{'file':<48} {'pages':>5} {'chars/pg':>8} {'tables':>6} {'conf':>5}  notes")
    for e in entries:
        if e["status"] != "ok":
            print(f"{e['file'][:48]:<48} FAILED  {e['error']}")
            continue
        notes = list(e["flags"])
        if e["file"] in evidence:
            found, missing = ocr_check(e["content"], evidence[e["file"]])
            e["ocr_evidence"] = {"expected": len(evidence[e["file"]]), "found": found, "missing": missing}
            notes.append(f"OCR evidence {found}/{len(evidence[e['file']])}")
        if e["billed"]:
            notes.append("parsed now")
        conf = f"{e['mean_confidence']:.2f}" if e["mean_confidence"] is not None else "-"
        print(
            f"{e['file'][:48]:<48} {e['pages']:>5} {e['chars_per_page']:>8} {e['tables']:>6} {conf:>5}  "
            + ", ".join(notes)
        )

    manifest = {
        "model": model,
        "content_format": CONTENT_FORMAT,
        "documents": [{k: v for k, v in e.items() if k != "content"} for e in entries],
    }
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    ok = [e for e in entries if e["status"] == "ok"]
    failed = [e for e in entries if e["status"] != "ok"]
    billed_pages = sum(e["pages"] for e in ok if e["billed"])
    flagged = [e for e in ok if e["flags"]]
    print(
        f"\n{len(ok)} parsed ({sum(e['billed'] for e in ok)} new, {billed_pages} pages billed), "
        f"{len(flagged)} flagged, {len(failed)} failed. Manifest: {(CACHE_DIR / 'manifest.json').relative_to(ROOT)}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
