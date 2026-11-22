"""Build the synthetic supplier pack (#6, #7).

Reads register.yaml and the sources in content/, applies the seeded defects
in defects.yaml, and writes Word, PDF and Excel files to data/synthetic/.
Every page carries the SAMPLE footer, and certificates also carry a
diagonal SAMPLE watermark. A full build also writes eval/defects.csv.

    uv run python tools/synthpack/build.py            # seeded pack + eval/defects.csv
    uv run python tools/synthpack/build.py --clean    # clean baseline to data/cache/clean-pack/
    uv run python tools/synthpack/build.py swms-heights hse-policy

Sources
    content/<id>.md    for docx and pdf documents (a small Markdown subset)
    content/<id>.yaml  for xlsx documents (sheets of columns and rows)

Markdown subset: # / ## / ### headings, paragraphs, "- " bullets, "1. "
numbered items, pipe tables (first row is the header), "> " notes,
**bold**, and a line containing only \\pagebreak.

Placeholders like {{number}}, {{rev}}, {{issued}}, {{review}}, {{owner}},
{{approver}}, {{title}}, {{check_date}} are filled from the register, so
document metadata lives in one place. Add _long for "2 March 2026" style.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONTENT = HERE / "content"
OUT = ROOT / "data" / "synthetic"
CLEAN_OUT = ROOT / "data" / "cache" / "clean-pack"
DEFECTS_CSV = ROOT / "eval" / "defects.csv"


# --------------------------------------------------------------------------
# Register and placeholders
# --------------------------------------------------------------------------


def load_register() -> tuple[dict, list[dict]]:
    reg = yaml.safe_load((HERE / "register.yaml").read_text())
    return reg["meta"], reg["documents"]


# --------------------------------------------------------------------------
# Seeded defects
# --------------------------------------------------------------------------


def load_defects() -> dict:
    return yaml.safe_load((HERE / "defects.yaml").read_text())


def patches_for(doc_id: str, defects: list[dict]) -> list[tuple[str, dict]]:
    """All patches that touch a document, as (defect id, patch), in file order."""
    out = []
    for d in defects:
        for p in d.get("patches", []):
            if p.get("doc", d["doc"]) == doc_id:
                out.append((d["id"], p))
    return out


def apply_register(doc: dict, patches: list[tuple[str, dict]]) -> dict | None:
    """Register overrides; None means the document is removed from the pack."""
    doc = dict(doc)
    for _, p in patches:
        if p.get("remove"):
            return None
        doc.update(p.get("register", {}))
    return doc


def apply_text(text: str, patches: list[tuple[str, dict]], where: str) -> str:
    for did, p in patches:
        if "truncate_from" in p:
            i = text.find(p["truncate_from"])
            if i < 0:
                raise ValueError(f"{did} on {where}: truncate_from text not found")
            text = text[:i].rstrip() + "\n"
        elif "find" in p:
            n = text.count(p["find"])
            if p.get("all"):
                if n < 1:
                    raise ValueError(f"{did} on {where}: no match for {p['find']!r}")
            elif n != p.get("count", 1):
                raise ValueError(f"{did} on {where}: {n} matches for {p['find']!r}, expected {p.get('count', 1)}")
            text = text.replace(p["find"], p["replace"])
    return text


def render_source(doc: dict, meta: dict, patches: list[tuple[str, dict]]) -> str:
    """Patched source text for a document (placeholders not yet filled)."""
    src = CONTENT / f"{doc['id']}.{'yaml' if doc['format'] == 'xlsx' else 'md'}"
    return apply_text(src.read_text(), patches, doc["id"])


def pdf_page(path: Path, evidence: str) -> int | None:
    """First page of a built PDF whose text contains the evidence (whitespace-insensitive)."""
    from pypdf import PdfReader

    want = re.sub(r"\s+", "", evidence)
    for n, page in enumerate(PdfReader(str(path)).pages, 1):
        if want in re.sub(r"\s+", "", page.extract_text() or ""):
            return n
    return None


def write_defects_csv(docs: dict[str, dict], spec: dict, scanned: set[str]) -> None:
    import csv

    DEFECTS_CSV.parent.mkdir(parents=True, exist_ok=True)
    cols = [
        "id",
        "kind",
        "document_number",
        "title",
        "file",
        "page",
        "location",
        "area",
        "expected_status",
        "evidence",
        "ocr",
        "note",
        "planted_by",
    ]
    with DEFECTS_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for d in spec["defects"]:
            doc = docs[d["doc"]]
            page = ""
            path = OUT / doc["file"]
            if doc["format"] == "pdf" and d.get("evidence") and path.exists():
                found = pdf_page(path, d["evidence"])
                if found is None:
                    raise ValueError(f"{d['id']}: evidence {d['evidence']!r} not found in {doc['file']}")
                page = found
            w.writerow(
                {
                    "id": d["id"],
                    "kind": d["kind"],
                    "document_number": doc["number"],
                    "title": doc["title"],
                    "file": doc["file"],
                    "page": page,
                    "location": d["location"],
                    "area": d["area"],
                    "expected_status": d["expected_status"],
                    "evidence": d.get("evidence", ""),
                    "ocr": "yes" if doc["file"] in scanned else "",
                    "note": d["note"],
                    "planted_by": d.get("planted_by", 7),
                }
            )


def fmt_date(d: dt.date) -> str:
    return d.strftime("%d/%m/%Y")


def fmt_long(d: dt.date) -> str:
    return f"{d.day} {d.strftime('%B %Y')}"


def fill(text: str, doc: dict, meta: dict) -> str:
    values: dict[str, str] = {}
    for src in (meta, doc):
        for k, v in src.items():
            if isinstance(v, dt.date):
                values[k] = fmt_date(v)
                values[k + "_long"] = fmt_long(v)
            else:
                values[k] = str(v)

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"{doc['id']}: unknown placeholder {{{{{key}}}}}")
        return values[key]

    return re.sub(r"\{\{\s*(\w+)\s*\}\}", sub, text)


def is_certificate(doc: dict) -> bool:
    return doc["id"].startswith("cert-")


# --------------------------------------------------------------------------
# Markdown subset -> blocks
# --------------------------------------------------------------------------


def parse_md(text: str) -> list[tuple]:
    blocks: list[tuple] = []
    para: list[str] = []
    lines = text.splitlines()

    def flush():
        if para:
            blocks.append(("p", " ".join(s.strip() for s in para)))
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if not s:
            flush()
        elif s == "\\pagebreak":
            flush()
            blocks.append(("pagebreak",))
        elif m := re.match(r"^(#{1,3})\s+(.*)", s):
            flush()
            blocks.append(("h", len(m.group(1)), m.group(2)))
        elif s.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip().strip("|")
                if not re.fullmatch(r"[\s|:\-]+", row):
                    rows.append([c.strip() for c in row.split("|")])
                i += 1
            blocks.append(("table", rows))
            continue
        elif s.startswith("- "):
            flush()
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:])
                i += 1
            blocks.append(("ul", items))
            continue
        elif re.match(r"^\d+\.\s", s):
            flush()
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            blocks.append(("ol", items))
            continue
        elif s.startswith("> "):
            flush()
            blocks.append(("note", s[2:]))
        else:
            para.append(s)
        i += 1
    flush()
    return blocks


def runs(text: str) -> list[tuple[str, bool]]:
    """Split on **bold** markers into (text, bold) runs."""
    parts = re.split(r"(\*\*.+?\*\*)", text)
    return [(p[2:-2], True) if p.startswith("**") else (p, False) for p in parts if p]


# --------------------------------------------------------------------------
# DOCX
# --------------------------------------------------------------------------


def build_docx(doc: dict, meta: dict, blocks: list[tuple], path: Path) -> None:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    d = Document()
    normal = d.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10)

    sec = d.sections[0]
    if doc.get("landscape"):
        sec.orientation = WD_ORIENT.LANDSCAPE
        sec.page_width, sec.page_height = sec.page_height, sec.page_width
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Cm(2))
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2)

    def shade(cell, hex_fill: str):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_fill)
        tcPr.append(shd)

    def borders(table):
        """Explicit borders, so viewers that ignore the Table Grid style still draw them."""
        tblPr = table._tbl.tblPr
        el = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            b = OxmlElement(f"w:{edge}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "4")
            b.set(qn("w:space"), "0")
            b.set(qn("w:color"), "808080")
            el.append(b)
        tblPr.append(el)

    def add_runs(p, text: str, size=None, bold_all=False):
        for t, b in runs(text):
            r = p.add_run(t)
            r.bold = b or bold_all
            if size:
                r.font.size = Pt(size)

    def field(p, code: str):
        r = p.add_run()
        for tag, attr in (("w:fldChar", "begin"), ("w:instrText", None), ("w:fldChar", "end")):
            el = OxmlElement(tag)
            if attr:
                el.set(qn("w:fldCharType"), attr)
            else:
                el.set(qn("xml:space"), "preserve")
                el.text = code
            r._r.append(el)
        r.font.size = Pt(8)

    # Header: company | title | number and revision
    usable = sec.page_width - sec.left_margin - sec.right_margin
    ht = sec.header.add_table(1, 3, usable)
    ht.style = "Table Grid"
    borders(ht)
    cells = ht.rows[0].cells
    add_runs(cells[0].paragraphs[0], meta["supplier"], size=8, bold_all=True)
    add_runs(cells[1].paragraphs[0], doc["title"], size=9, bold_all=True)
    cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    rev_line = f"Doc No: {doc['number']}\nRev: {doc['rev']}   Issued: {fmt_date(doc['issued'])}"
    add_runs(cells[2].paragraphs[0], rev_line, size=8)
    sec.header.paragraphs[0].text = ""

    # Footer: SAMPLE | uncontrolled | page X of Y
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run(f"{meta['footer']}  ·  Uncontrolled when printed  ·  Page ")
    r.font.size = Pt(8)
    r.font.color.rgb = RGBColor(0x80, 0x00, 0x00)
    field(fp, "PAGE")
    fp.add_run(" of ").font.size = Pt(8)
    field(fp, "NUMPAGES")

    for b in blocks:
        kind = b[0]
        if kind == "h":
            h = d.add_heading(level=b[1])
            add_runs(h, b[2])
        elif kind == "p":
            add_runs(d.add_paragraph(), b[1])
        elif kind == "note":
            p = d.add_paragraph()
            for t, bold in runs(b[1]):
                rr = p.add_run(t)
                rr.italic = True
                rr.bold = bold
        elif kind == "ul":
            for item in b[1]:
                add_runs(d.add_paragraph(style="List Bullet"), item)
        elif kind == "ol":
            for n, item in enumerate(b[1], 1):
                p = d.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.75)
                p.paragraph_format.first_line_indent = Cm(-0.75)
                add_runs(p, f"{n}.\t{item}")
        elif kind == "table":
            rows = b[1]
            ncols = max(len(r) for r in rows)
            t = d.add_table(rows=len(rows), cols=ncols)
            t.style = "Table Grid"
            borders(t)
            for ri, row in enumerate(rows):
                for ci in range(ncols):
                    cell = t.cell(ri, ci)
                    text = row[ci] if ci < len(row) else ""
                    cp = cell.paragraphs[0]
                    for line_no, line in enumerate(text.split("<br>")):
                        if line_no:
                            cp = cell.add_paragraph()
                        add_runs(cp, line, size=9, bold_all=(ri == 0))
                    if ri == 0:
                        shade(cell, "D9D9D9")
            d.add_paragraph()
        elif kind == "pagebreak":
            d.add_page_break()

    cp = d.core_properties
    cp.title = doc["title"]
    cp.subject = doc["number"]
    cp.author = doc["owner"]
    cp.last_modified_by = doc["owner"]
    cp.keywords = meta["footer"]
    cp.comments = f"{meta['footer']}. Rev {doc['rev']}."
    issued = dt.datetime.combine(doc["issued"], dt.time(9, 0))
    cp.created = issued
    cp.modified = issued
    cp.revision = 1
    d.save(path)


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------


def build_pdf(doc: dict, meta: dict, blocks: list[tuple], path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (
        ListFlowable,
        ListItem,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    cert = is_certificate(doc)
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=10, leading=13.5)
    cellst = ParagraphStyle("cell", parent=body, fontSize=9, leading=11.5)
    cellhd = ParagraphStyle("cellhd", parent=cellst, fontName="Helvetica-Bold")
    note = ParagraphStyle("note", parent=body, fontName="Helvetica-Oblique")
    heads = {
        1: ParagraphStyle(
            "h1",
            parent=ss["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=15,
            alignment=TA_CENTER if cert else 0,
            spaceAfter=10,
        ),
        2: ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12),
        3: ParagraphStyle("h3", parent=ss["Heading3"], fontName="Helvetica-Bold", fontSize=10.5),
    }

    def html(text: str) -> str:
        text = text.replace("&", "&amp;").replace("<br>", "\x00").replace("<", "&lt;").replace(">", "&gt;")
        text = text.replace("\x00", "<br/>")
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)

    story = []
    width = A4[0] - 4 * cm
    for b in blocks:
        kind = b[0]
        if kind == "h":
            story.append(Paragraph(html(b[2]), heads[b[1]]))
        elif kind == "p":
            story.append(Paragraph(html(b[1]), body))
            story.append(Spacer(1, 4))
        elif kind == "note":
            story.append(Paragraph(html(b[1]), note))
            story.append(Spacer(1, 4))
        elif kind in ("ul", "ol"):
            items = [ListItem(Paragraph(html(t), body), leftIndent=14) for t in b[1]]
            story.append(
                ListFlowable(
                    items,
                    bulletType="bullet" if kind == "ul" else "1",
                    start=None if kind == "ul" else 1,
                    leftIndent=14,
                    bulletFontSize=8 if kind == "ul" else 10,
                )
            )
            story.append(Spacer(1, 4))
        elif kind == "table":
            rows = b[1]
            ncols = max(len(r) for r in rows)
            data = [
                [
                    Paragraph(html(r[c] if c < len(r) else ""), cellhd if ri == 0 and len(rows) > 1 else cellst)
                    for c in range(ncols)
                ]
                for ri, r in enumerate(rows)
            ]
            t = Table(data, colWidths=[width / ncols] * ncols, repeatRows=1)
            style = [("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]
            if len(rows) > 1:
                style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9D9D9")))
            t.setStyle(TableStyle(style))
            story += [t, Spacer(1, 8)]
        elif kind == "pagebreak":
            story.append(PageBreak())

    header_left = doc["approver"] if cert else meta["supplier"]

    class Numbered(rl_canvas.Canvas):
        """Two-pass canvas so the footer can say 'Page X of Y'."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total: int):
            w, h = A4
            self.saveState()
            self.setFont("Helvetica-Bold", 9)
            self.drawString(2 * cm, h - 1.4 * cm, header_left)
            self.setFont("Helvetica", 8)
            right = doc["number"] if cert else f"{doc['number']}  Rev {doc['rev']}"
            self.drawRightString(w - 2 * cm, h - 1.4 * cm, right)
            self.setStrokeColor(colors.grey)
            self.line(2 * cm, h - 1.6 * cm, w - 2 * cm, h - 1.6 * cm)
            self.setFillColor(colors.HexColor("#800000"))
            self.drawCentredString(w / 2, 1.2 * cm, f"{meta['footer']}  ·  Page {self._pageNumber} of {total}")
            if cert:
                self.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.12))
                self.setFont("Helvetica-Bold", 90)
                self.translate(w / 2, h / 2)
                self.rotate(40)
                self.drawCentredString(0, 0, "SAMPLE")
            self.restoreState()

    pdf = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.3 * cm,
        bottomMargin=2 * cm,
        title=doc["title"],
        author=doc["owner"],
        subject=doc["number"],
        keywords=meta["footer"],
        creator="IVH document control",
    )
    pdf.build(story, canvasmaker=Numbered)


# --------------------------------------------------------------------------
# XLSX
# --------------------------------------------------------------------------


def build_xlsx(doc: dict, meta: dict, spec: dict, path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="999999")
    grid = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="D9D9D9")

    for sheet in spec["sheets"]:
        ws = wb.create_sheet(sheet["name"])
        ws["A1"] = f"{meta['supplier']} – {doc['title']}"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = (
            f"Doc No: {doc['number']}   Rev: {doc['rev']}   Updated: {fmt_date(doc['issued'])}   Owner: {doc['owner']}"
        )
        ws["A3"] = meta["footer"]
        ws["A3"].font = Font(bold=True, color="800000")
        if sheet.get("note"):
            ws["A4"] = fill(sheet["note"], doc, meta)
            ws["A4"].font = Font(italic=True)
        hr = 6
        cols = sheet["columns"]
        for ci, name in enumerate(cols, 1):
            c = ws.cell(row=hr, column=ci, value=name)
            c.font = Font(bold=True)
            c.fill = head_fill
            c.border = grid
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for ri, row in enumerate(sheet.get("rows", []), hr + 1):
            for ci, val in enumerate(row, 1):
                c = ws.cell(row=ri, column=ci, value=val)
                c.border = grid
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if isinstance(val, dt.date):
                    c.number_format = "dd/mm/yyyy"
        widths = sheet.get("widths") or [max(10, min(40, len(str(n)) + 4)) for n in cols]
        for ci, wdt in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(ci)].width = wdt
        ws.row_dimensions[hr].height = 30
        ws.freeze_panes = ws.cell(row=hr + 1, column=sheet.get("freeze_cols", 0) + 1)
        ws.oddFooter.center.text = f"{meta['footer']} – Page &P of &N"
        ws.oddHeader.left.text = meta["supplier"]
        ws.oddHeader.right.text = f"{doc['number']}"
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToHeight = 0

    wb.properties.title = doc["title"]
    wb.properties.subject = doc["number"]
    wb.properties.creator = doc["owner"]
    wb.properties.keywords = meta["footer"]
    issued = dt.datetime.combine(doc["issued"], dt.time(9, 0))
    wb.properties.created = issued
    wb.properties.modified = issued
    wb.save(path)


# --------------------------------------------------------------------------


def normalise_zip(path: Path) -> None:
    """Rewrite a docx/xlsx with fixed zip timestamps so rebuilds are byte-identical."""
    import zipfile

    with zipfile.ZipFile(path) as z:
        entries = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            if name == "docProps/core.xml":
                # openpyxl stamps "modified" with the current time on save; pin it to "created".
                xml = data.decode()
                created = re.search(r"<dcterms:created[^>]*>([^<]*)<", xml)
                if created:
                    xml = re.sub(r"(<dcterms:modified[^>]*>)[^<]*(<)", rf"\g<1>{created.group(1)}\g<2>", xml)
                data = xml.encode()
            z.writestr(zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)), data, compress_type=zipfile.ZIP_DEFLATED)


def build_one(doc: dict, meta: dict, patches: list[tuple[str, dict]], out: Path) -> None:
    from reportlab import rl_config

    rl_config.invariant = 1  # fixed PDF creation date and ID, so rebuilds are byte-identical
    text = render_source(doc, meta, patches)
    if doc["format"] == "xlsx":
        build_xlsx(doc, meta, yaml.safe_load(text), out)
    else:
        blocks = parse_md(fill(text, doc, meta))
        (build_docx if doc["format"] == "docx" else build_pdf)(doc, meta, blocks, out)
    if doc["format"] in ("docx", "xlsx"):
        normalise_zip(out)


def load_mess() -> dict:
    spec = yaml.safe_load((HERE / "mess.yaml").read_text())
    return {k: spec.get(k) or [] for k in ("scans", "photos", "copies")}


def scanned_files(docs: list[dict], mess: dict) -> set[str]:
    """Pack file names that are image-only scans (no text layer)."""
    by_id = {d["id"]: d for d in docs}
    return {by_id[s["doc"]]["file"] for s in mess["scans"]}


def digital_pdf(doc_id: str, out: Path, clean: bool = False) -> Path:
    """Build the digital (pre-scan) PDF of one document, defects applied unless clean.

    Used to read the text of scanned documents, which have no text layer."""
    meta, docs = load_register()
    doc = next(d for d in docs if d["id"] == doc_id)
    patches = [] if clean else patches_for(doc_id, load_defects()["defects"])
    patched = apply_register(doc, patches)
    if patched is None:
        raise ValueError(f"{doc_id} is removed from the pack by a seeded defect")
    build_one(patched, meta, patches, out)
    return out


def apply_mess(out_dir: Path, docs: dict[str, dict], built: set[str], mess: dict) -> list[str]:
    """Photos and copies from the digital files first, then turn scans image-only."""
    import mess as effects

    rel = out_dir.relative_to(ROOT)
    made = []
    for p in mess["photos"]:
        if p["doc"] in built:
            effects.photo_page(out_dir / docs[p["doc"]]["file"], p.get("page", 1), out_dir / p["file"], p["tilt"])
            made.append(p["file"])
            print(f"  photo  {p['doc']:<24} -> {rel}/{p['file']}")
    for c in mess["copies"]:
        if c["doc"] in built:
            effects.copy_file(out_dir / docs[c["doc"]]["file"], out_dir / c["file"])
            made.append(c["file"])
            print(f"  copy   {c['doc']:<24} -> {rel}/{c['file']}")
    for s in mess["scans"]:
        if s["doc"] in built:
            path = out_dir / docs[s["doc"]]["file"]
            effects.scan_pdf(path, path, rotate=s["rotate"], darkness=s.get("darkness", 0.0), dpi=s.get("dpi", 150))
            print(f"  scan   {s['doc']:<24} -> {rel}/{path.name} (image only)")
    return made


def main(argv: list[str]) -> int:
    clean = "--clean" in argv
    wanted = {a for a in argv if not a.startswith("--")}
    meta, docs = load_register()
    spec = {"defects": []} if clean else load_defects()
    if not clean and spec["check_date"] != meta["check_date"]:
        print(f"check_date differs: register {meta['check_date']}, defects {spec['check_date']}")
        return 1
    unknown = wanted - {d["id"] for d in docs}
    if unknown:
        print(f"Unknown ids: {', '.join(sorted(unknown))}")
        return 1

    out_dir = CLEAN_OUT if clean else OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    rel = out_dir.relative_to(ROOT)
    built = removed = 0
    final: dict[str, dict] = {}
    for doc in docs:
        if wanted and doc["id"] not in wanted:
            continue
        patches = patches_for(doc["id"], spec["defects"])
        patched = apply_register(doc, patches)
        out = out_dir / doc["file"]
        final[doc["id"]] = patched or doc
        if patched is None:
            if out.exists():
                out.unlink()
            removed += 1
            print(f"  removed {doc['id']:<23} (seeded defect)")
            continue
        build_one(patched, meta, patches, out)
        built += 1
        tag = f"  [{', '.join(sorted({d for d, _ in patches}))}]" if patches else ""
        print(f"  built  {doc['id']:<24} -> {rel}/{doc['file']}{tag}")

    # defects.csv takes its page numbers from the digital PDFs, so write it before scanning.
    mess = load_mess()
    if not clean and not wanted:
        write_defects_csv(final, spec, scanned_files(docs, mess))
        print(f"  wrote  {DEFECTS_CSV.relative_to(ROOT)} ({len(spec['defects'])} rows)")
    built_ids = {d for d in final if (out_dir / final[d]["file"]).exists()}
    extra = apply_mess(out_dir, final, built_ids, mess)

    if not wanted:
        # Remove generated files that are no longer expected (renamed or dropped).
        expected = {d["file"] for d in final.values()} | set(extra) | {"README.md"}
        for f in sorted(out_dir.iterdir()):
            if f.is_file() and f.name not in expected:
                f.unlink()
                print(f"  stale  {rel}/{f.name} deleted")
    print(f"{built} built, {removed} removed, {len(mess['scans'])} scanned, {len(extra)} duplicates added")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
