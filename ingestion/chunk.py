"""Split the parsed pack into chunks for the search index (#11).

    uv run python -m ingestion.chunk

Reads the Document Intelligence results cached by `ingestion.parse` and writes
data/cache/chunks.jsonl, one chunk per line.

How documents are split:

- Word and PDF files (Document Intelligence Markdown): by section heading, and
  never across a page break, so every chunk cites one page. A section over
  MAX_CHARS is split at paragraph or table-row boundaries, and a split table
  repeats its header row. Sections too small to stand alone are merged into
  the next one on the same page.
- Excel files are read cell by cell with openpyxl instead. Document Intelligence
  returns a sheet as one cell per line and dates as serial numbers (46523), so
  which value sits in which column is lost. Each sheet is a "page" (its 1-based
  position, as Document Intelligence numbers them), and chunks hold whole rows
  under the sheet's header row.

Every chunk keeps the file name, document number, title, type and revision
(read from the document itself, not from the pack's register), its page and
section, every date found in its text, and whether its text came through OCR.
A chunk is `superseded` when another document in the pack has the same number
and a later revision.
Byte-identical copies are chunked once, and the other file names are kept in
`copies`.

The report checks each chunk against the test set: every evidence string in
eval/qa.jsonl should sit whole inside one chunk of its file.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from ingestion.config import CACHE_DIR, PACK_DIR, ROOT, pack_files

CHUNKS_PATH = ROOT / "data" / "cache" / "chunks.jsonl"
MAX_CHARS = 2000  # about 500 tokens: a section, or a screenful of table rows
MIN_CHARS = 300  # smaller sections are merged into the next one on the page
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


# --- Dates -----------------------------------------------------------------

MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ]
    )
    for m in names
}
DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")  # Australian day/month/year
ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
WORDY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b")


def find_dates(text: str) -> list[str]:
    """Every real calendar date in the text, as sorted, unique ISO strings."""
    found = set()
    candidates = [(int(y), int(m), int(d)) for d, m, y in DMY.findall(text)]
    candidates += [(int(y), int(m), int(d)) for y, m, d in ISO.findall(text)]
    candidates += [(int(y), MONTHS[m.lower()], int(d)) for d, m, y in WORDY.findall(text) if m.lower() in MONTHS]
    for y, m, d in candidates:
        with contextlib.suppress(ValueError):  # 31/02, 13/13 and the like
            found.add(dt.date(y, m, d).isoformat())
    return sorted(found)


# --- Document metadata, read from the text ---------------------------------

CODE = r"[A-Z][A-Z0-9]*(?:[-/][A-Z0-9]+)+"
LABELLED_NUMBER = re.compile(
    r"(?i:\b(?:doc(?:ument)?\.?\s*(?:no\.?|number|#)|form(?:\s+no\.?)?|(?:policy|licence|license|certificate|"
    r"report|permit)\s+(?:number|no\.?)))\s*[:|]?\s*(" + CODE + r")"
)
ANY_NUMBER = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+){2,}\b")
REVISION = re.compile(r"\bRev(?:ision)?\b\.?\s*[:|]?\s*(?:No\.?\s*)?([A-Z0-9]{1,3}|-)(?!\w)")
VERSION = re.compile(r"(?i:\bversion)\s*[:|]?\s*(\d+(?:\.\d+)?)\b")
PAGE_HEADER = re.compile(r'<!--\s*PageHeader="([^"]*)"\s*-->')

# First match wins; title keywords first, then the type code in the document number.
DOC_TYPES = [
    ("certificate of currency", "insurance certificate"),
    ("insurance", "insurance certificate"),
    ("licence", "licence"),
    ("license", "licence"),
    ("inspection", "inspection report"),
    ("statement of attainment", "training certificate"),
    ("statements of attainment", "training certificate"),
    ("certificate", "certificate"),
    ("swms", "swms"),
    ("safe work method", "swms"),
    ("jha", "jha"),
    ("job hazard", "jha"),
    ("minutes", "minutes"),
    ("audit", "audit report"),
    ("organisation chart", "org chart"),
    ("organizational chart", "org chart"),
    ("org chart", "org chart"),
    ("toolbox", "record"),
    ("checklist", "record"),
    ("record", "record"),
    ("register", "register"),
    ("matrix", "register"),
    ("policy", "policy"),
    ("plan", "plan"),
    ("procedure", "procedure"),
]
TYPE_CODES = {
    "POL": "policy",
    "PLN": "plan",
    "PRO": "procedure",
    "SWMS": "swms",
    "JHA": "jha",
    "REG": "register",
    "FRM": "record",
    "REC": "record",
}


def find_number(text: str) -> str | None:
    """The document's own number: a labelled one ('Doc No: ...'), else the first code in a page header."""
    if m := LABELLED_NUMBER.search(text):
        return m.group(1)
    for header in PAGE_HEADER.findall(text):
        if m := ANY_NUMBER.search(header):
            return m.group(0)
    m = ANY_NUMBER.search(text)
    return m.group(0) if m else None


def find_revision(text: str) -> str | None:
    """The first revision stated: page headers and document control come before revision history tables."""
    for source in [*PAGE_HEADER.findall(text), text]:
        if m := REVISION.search(source):
            return None if m.group(1) == "-" else m.group(1)
    m = VERSION.search(text)
    return m.group(1) if m else None


def doc_type(title: str, number: str | None) -> str:
    t = title.lower()
    for keyword, kind in DOC_TYPES:
        if re.search(rf"\b{re.escape(keyword)}\b", t):
            return kind
    for part in (number or "").split("-"):
        if part in TYPE_CODES:
            return TYPE_CODES[part]
    return "other"


def clean_title(title: str) -> str:
    """Drop a leading company name: 'Isaac Valley Hydraulics Pty Ltd - Plant Register' -> 'Plant Register'."""
    parts = re.split(r"\s+[–—-]\s+", title.strip(), maxsplit=1)
    if len(parts) == 2 and re.search(r"\b(?:Pty|Ltd|Limited|Inc)\b", parts[0]):
        return parts[1]
    return title.strip()


# --- Blocks: the pieces a document is made of ------------------------------


@dataclass
class Block:
    kind: str  # heading | text | table
    page: int
    text: str = ""  # heading or paragraph text
    level: int = 0  # heading level, 1 = '#'
    header: str | None = None  # table header row, as 'a | b | c'
    rows: list[str] = field(default_factory=list)  # table body rows
    caption: str | None = None

    def render(self) -> str:
        if self.kind == "heading":
            return f"{'#' * self.level} {self.text}"
        if self.kind == "table":
            return "\n".join(x for x in [self.caption, self.header, *self.rows] if x)
        return self.text


class TableParser(HTMLParser):
    """Rows of cell text from one Document Intelligence <table>, plus its caption and whether row 1 is a header."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[bool, list[str]]] = []
        self.caption: str | None = None
        self._cell: list[str] | None = None
        self._caption: list[str] | None = None
        self._row: list[str] = []
        self._row_is_header = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row, self._row_is_header = [], False
        elif tag in ("td", "th"):
            self._cell = []
            self._row_is_header |= tag == "th"
        elif tag == "caption":
            self._caption = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(squash("".join(self._cell)))
            self._cell = None
        elif tag == "tr":
            self.rows.append((self._row_is_header, self._row))
        elif tag == "caption" and self._caption is not None:
            self.caption = squash("".join(self._caption))
            self._caption = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        elif self._caption is not None:
            self._caption.append(data)


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def table_block(html: str, page: int) -> Block:
    p = TableParser()
    p.feed(html)
    rows = [(is_header, " | ".join(cells)) for is_header, cells in p.rows if any(cells)]
    header = rows[0][1] if rows and rows[0][0] else None
    body = [r for _, r in rows[1:]] if header else [r for _, r in rows]
    return Block("table", page, header=header, rows=body, caption=p.caption)


COMMENT = re.compile(r"<!--.*?-->", re.S)
TABLE = re.compile(r"<table>.*?</table>", re.S)
FIGURE = re.compile(r"</?figure>")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def page_texts(result: dict) -> list[tuple[int, str]]:
    """(page number, Markdown) for each page, cut from the content by the page spans."""
    content = result.get("content") or ""
    pages = []
    for p in result.get("pages") or []:
        text = "".join(content[s["offset"] : s["offset"] + s["length"]] for s in p.get("spans") or [])
        pages.append((p["pageNumber"], text))
    return pages or [(1, content)]


def markdown_blocks(result: dict) -> list[Block]:
    blocks: list[Block] = []
    for page, text in page_texts(result):
        text = FIGURE.sub("", COMMENT.sub("", text))
        pos = 0
        for m in [*TABLE.finditer(text), None]:
            before = text[pos : m.start() if m else len(text)]
            for para in re.split(r"\n\s*\n", before):
                lines = [ln.strip() for ln in para.strip().splitlines() if ln.strip()]
                plain: list[str] = []
                for ln in lines:
                    if h := HEADING.match(ln):
                        if plain:
                            blocks.append(Block("text", page, text=" ".join(plain)))
                            plain = []
                        blocks.append(Block("heading", page, text=squash(h.group(2)), level=len(h.group(1))))
                    else:
                        plain.append(ln)
                if plain:
                    blocks.append(Block("text", page, text=" ".join(plain)))
            if m:
                blocks.append(table_block(m.group(0), page))
                pos = m.end()
    return blocks


def cell(v) -> str:
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%d/%m/%Y")
    return "" if v is None else squash(str(v))


def sheet_row(values) -> str:
    cells = [cell(v) for v in values]
    while cells and not cells[-1]:
        cells.pop()
    return " | ".join(cells)


def workbook_blocks(path: Path) -> list[Block]:
    """A heading per sheet, the lines above its table, then the table: header row and data rows.

    The header row is the first row with three or more filled cells; everything above it is
    one-cell lines (title, document control, notes)."""
    import openpyxl

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    blocks: list[Block] = []
    for page, ws in enumerate(wb.worksheets, start=1):
        blocks.append(Block("heading", page, text=ws.title, level=1))
        table: Block | None = None
        for values in ws.iter_rows(values_only=True):
            row = sheet_row(values)
            if not row:
                continue
            filled = sum(1 for v in values if v is not None and str(v).strip())
            if table is None and filled >= 3:
                table = Block("table", page, header=row)
            elif table is None:
                blocks.append(Block("text", page, text=row))
            else:
                table.rows.append(row)
        if table:
            blocks.append(table)
    wb.close()
    return blocks


# --- Sections and chunks ---------------------------------------------------


@dataclass
class Piece:
    """Text that will become one chunk: rendered blocks under one heading path, on one page."""

    page: int
    path: list[str]
    parts: list[str]

    @property
    def text(self) -> str:
        return "\n\n".join(self.parts)


def split_long(block: Block, room: int, first_room: int | None = None) -> list[str]:
    """Split one block that is too big for a chunk: tables by rows (header repeated), text by sentences.

    The first piece gets `first_room`, the space left in the chunk it will join, so a table
    starts straight after the text that introduces it."""
    limit = first_room if first_room is not None else room
    if block.kind == "table":
        lead = "\n".join(x for x in [block.caption, block.header] if x)
        out, rows = [], []
        for r in block.rows:
            if len(lead) + sum(len(x) + 1 for x in [*rows, r]) > limit:
                if rows:  # a single row bigger than a chunk is kept whole
                    out.append("\n".join(x for x in [lead, *rows] if x))
                rows, limit = [], room
            rows.append(r)
        out.append("\n".join(x for x in [lead, *rows] if x))
        return out
    out, cur = [], ""
    for sentence in re.split(r"(?<=[.!?;])\s+", block.text):
        while len(sentence) > room:  # no sentence breaks: cut at a space
            cut = sentence.rfind(" ", 0, room)
            cut = cut if cut > 0 else room
            out.append((cur + " " + sentence[:cut]).strip())
            cur, sentence = "", sentence[cut:].strip()
        if cur and len(cur) + 1 + len(sentence) > room:
            out.append(cur)
            cur = ""
        cur = (cur + " " + sentence).strip()
    if cur:
        out.append(cur)
    return out


def sections(blocks: list[Block]) -> list[Piece]:
    """Group blocks by heading path and page. Headings with nothing under them carry into the next section."""
    out: list[Piece] = []
    stack: list[tuple[int, str]] = []
    pending: list[str] = []  # rendered headings waiting for body text
    current: Piece | None = None
    for b in blocks:
        if b.kind == "heading":
            stack = [(lvl, t) for lvl, t in stack if lvl < b.level] + [(b.level, b.text)]
            pending.append(b.render())
            current = None
            continue
        path = [t for i, (_, t) in enumerate(stack) if i == 0 or t != stack[i - 1][1]]
        if current is None or current.page != b.page:
            # A section continuing on a new page restates its heading so the chunk stands alone.
            lead = pending or ([f"{'#' * stack[-1][0]} {stack[-1][1]} (continued)"] if stack else [])
            current = Piece(b.page, path, list(lead))
            pending = []
            out.append(current)
        current.parts.append(b.render())
    if pending:  # trailing headings with no body
        out.append(Piece(blocks[-1].page if blocks else 1, [t for _, t in stack], pending))
    return out


def fit(piece: Piece, blocks_by_text: dict[str, Block]) -> list[Piece]:
    """Cut a section over MAX_CHARS into pieces at block boundaries; split any single block that is too big."""
    if len(piece.text) <= MAX_CHARS:
        return [piece]
    headings = [p for p in piece.parts if p.startswith("#")]
    title = headings[-1] if headings else ""
    room = MAX_CHARS - len(title) - 2
    out: list[Piece] = []
    cur: list[str] = []
    for part in piece.parts:
        subparts = [part]
        if len(part) > room and part in blocks_by_text:
            left = MAX_CHARS - len("\n\n".join(cur)) - 2 if cur else room
            subparts = split_long(blocks_by_text[part], room, first_room=left)
        for s in subparts:
            if cur and len("\n\n".join([*cur, s])) > MAX_CHARS:
                out.append(Piece(piece.page, piece.path, cur))
                cur = [title] if title and s != title else []
            cur.append(s)
    if cur:
        out.append(Piece(piece.page, piece.path, cur))
    return out


def merge_small(pieces: list[Piece]) -> list[Piece]:
    """Fold a small piece into the next one on the same page, when the two still fit.

    A small piece with nothing after it on its page joins the one before instead."""

    def joinable(a: Piece, b: Piece) -> bool:
        return a.page == b.page and len(a.text) + 2 + len(b.text) <= MAX_CHARS

    out: list[Piece] = []
    for p in pieces:
        prev = out[-1] if out else None
        if prev and len(prev.text) < MIN_CHARS and joinable(prev, p):
            out[-1] = Piece(prev.page, prev.path, prev.parts + p.parts)
        else:
            out.append(p)
    for i in range(len(out) - 1, 0, -1):
        last_on_page = i == len(out) - 1 or out[i + 1].page != out[i].page
        if last_on_page and len(out[i].text) < MIN_CHARS and joinable(out[i - 1], out[i]):
            out[i - 1 : i + 1] = [Piece(out[i - 1].page, out[i - 1].path, out[i - 1].parts + out[i].parts)]
    return out


def pieces(blocks: list[Block]) -> list[Piece]:
    by_text = {b.render(): b for b in blocks if b.kind != "heading"}
    return merge_small([f for s in sections(blocks) for f in fit(s, by_text)])


# --- Documents -------------------------------------------------------------


def has_text_layer(path: Path) -> bool:
    from pypdf import PdfReader

    return any((p.extract_text() or "").strip() for p in PdfReader(str(path)).pages)


def is_ocr(path: Path) -> bool:
    """True when the text can only have come from OCR: a photo, or a PDF with no text layer (a scan)."""
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return True
    return suffix == ".pdf" and not has_text_layer(path)


def document_meta(path: Path, blocks: list[Block], raw: str) -> dict:
    """File, number, title, type and revision. `raw` is the text to search, page headers included."""
    headings = [b.text for b in blocks if b.kind == "heading"]
    if path.suffix.lower() == ".xlsx":
        first = next((b.text for b in blocks if b.kind == "text"), None)
        title = clean_title(first or path.stem)
    else:
        h1 = [b.text for b in blocks if b.kind == "heading" and b.level == 1]
        title = clean_title((h1 or headings or [path.stem])[0])
    number = find_number(raw)
    return {
        "file": path.name,
        "document_number": number,
        "title": title,
        "doc_type": doc_type(title, number),
        "revision": find_revision(raw),
    }


def chunk_document(path: Path, result: dict | None = None, digest: str | None = None) -> list[dict]:
    """Chunks for one pack file. `result` is the cached Document Intelligence result (ignored for Excel)."""
    digest = digest or hashlib.sha256(path.read_bytes()).hexdigest()
    if path.suffix.lower() == ".xlsx":
        blocks = workbook_blocks(path)
        raw = "\n".join(b.render() for b in blocks)
        parser, ocr = "openpyxl", False
    else:
        if result is None:
            raise ValueError(f"{path.name}: no Document Intelligence result")
        blocks = markdown_blocks(result)
        raw = result.get("content") or ""
        parser, ocr = "document-intelligence", is_ocr(path)
    meta = document_meta(path, blocks, raw)
    chunks = []
    for i, p in enumerate(pieces(blocks)):
        sheet = None
        if parser == "openpyxl":
            sheet = p.path[0] if p.path else None
        chunks.append(
            {
                "id": f"{digest[:16]}-{i:03d}",
                **meta,
                "copies": [],
                "superseded": False,
                "page": p.page,
                "sheet": sheet,
                "section": " > ".join(p.path) or None,
                "dates": find_dates(p.text),
                "ocr": ocr,
                "parser": parser,
                "sha256": digest,
                "chunk": i,
                "text": p.text,
            }
        )
    return chunks


def embedding_text(chunk: dict) -> str:
    """What gets embedded: a line saying which document and section, then the chunk's text."""
    doc = " ".join(x for x in [chunk["document_number"], f"Rev {chunk['revision']}" if chunk["revision"] else ""] if x)
    where = f"{chunk['title']} ({doc})" if doc else chunk["title"]
    lead = f"{where}. Section: {chunk['section']}." if chunk["section"] else f"{where}."
    return f"{lead}\n\n{chunk['text']}"


# --- The pack --------------------------------------------------------------


def revision_key(rev: str) -> tuple[int, int, str]:
    """Order revisions: 1 < 2 < 10, and A < B < Z < AA."""
    return (0, int(rev), "") if rev.isdigit() else (1, len(rev), rev)


def mark_superseded(chunks: list[dict]) -> None:
    """Flag chunks of an older revision of a document that is in the pack at a later revision."""
    latest: dict[str, str] = {}
    for c in chunks:
        n, rev = c["document_number"], c["revision"]
        if n and rev and (n not in latest or revision_key(rev) > revision_key(latest[n])):
            latest[n] = rev
    for c in chunks:
        n, rev = c["document_number"], c["revision"]
        c["superseded"] = bool(n and rev and revision_key(rev) < revision_key(latest[n]))


def load_result(entry: dict) -> dict:
    return json.loads((CACHE_DIR / entry["cache"]).read_text())["result"]


def chunk_pack(pack_dir: Path = PACK_DIR) -> list[dict]:
    """Chunks for every file in the pack. Byte-identical copies are chunked once under the shortest name."""
    manifest_path = CACHE_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"documents": []}
    parsed = {e["file"]: e for e in manifest["documents"] if e.get("status") == "ok"}

    by_digest: dict[str, list[Path]] = {}
    for p in pack_files(pack_dir):
        by_digest.setdefault(hashlib.sha256(p.read_bytes()).hexdigest(), []).append(p)

    chunks: list[dict] = []
    missing = []
    for digest, paths in by_digest.items():
        main, *copies = sorted(paths, key=lambda p: (len(p.name), p.name))
        if main.suffix.lower() == ".xlsx":
            doc = chunk_document(main, digest=digest)
        elif main.name in parsed:
            doc = chunk_document(main, load_result(parsed[main.name]), digest=digest)
        else:
            missing.append(main.name)
            continue
        for c in doc:
            c["copies"] = [p.name for p in copies]
        chunks += doc
    if missing:
        raise SystemExit(f"Not parsed yet: {', '.join(missing)}. Run: uv run python -m ingestion.parse")
    mark_superseded(chunks)
    return sorted(chunks, key=lambda c: (c["file"], c["chunk"]))


def evidence_coverage(chunks: list[dict]) -> tuple[int, list[tuple[str, str, str]]]:
    """How many test-set evidence strings sit whole inside a chunk of their file (or a copy of it)."""
    from ingestion.parse import flat

    qa = ROOT / "eval" / "qa.jsonl"
    if not qa.exists():
        return 0, []
    texts: dict[str, list[str]] = {}
    for c in chunks:
        for name in [c["file"], *c["copies"]]:
            texts.setdefault(name, []).append(flat(c["text"]))
    found, missing = 0, []
    for line in qa.open():
        q = json.loads(line)
        for s in q.get("sources", []):
            for e in s["evidence"]:
                if any(flat(e) in t for t in texts.get(s["file"], [])):
                    found += 1
                else:
                    missing.append((q["id"], s["file"], e))
    return found, missing


def main() -> int:
    chunks = chunk_pack()
    CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CHUNKS_PATH.open("w") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    print(f"{'file':<42} {'chunks':>6} {'max':>5}  {'number':<20} {'rev':<4} {'type':<21} ocr status")
    files = sorted({c["file"] for c in chunks})
    for name in files:
        doc = [c for c in chunks if c["file"] == name]
        d = doc[0]
        print(
            f"{name[:42]:<42} {len(doc):>6} {max(len(c['text']) for c in doc):>5}  "
            f"{(d['document_number'] or '-')[:20]:<20} {d['revision'] or '-':<4} {d['doc_type']:<21} "
            f"{'yes' if d['ocr'] else '':<3} {'superseded' if d['superseded'] else ''}"
        )
    found, missing = evidence_coverage(chunks)
    sizes = sorted(len(c["text"]) for c in chunks)
    print(
        f"\n{len(chunks)} chunks from {len(files)} documents (median {sizes[len(sizes) // 2]} chars, "
        f"max {sizes[-1]}). Written to {CHUNKS_PATH.relative_to(ROOT)}"
    )
    print(f"Test-set evidence inside one chunk: {found}/{found + len(missing)}")
    for qid, file, e in missing:
        print(f"  missing {qid} {file}: {e[:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
