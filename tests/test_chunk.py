"""Tests for chunking (#11), on three tricky documents and on the pieces that split them.

- table-heavy: the Training Matrix workbook, read from the committed pack
- scanned: the pre-start checklists, an image-only PDF whose tables run over two pages
- long: Safety Management Plan Rev B, 16 numbered sections in one Word "page"

Document Intelligence results are not in CI (data/cache/ is not committed), so the
two parsed documents are saved in tests/fixtures/parsed/ with just their content and
page spans. If the pack changes, re-parse and re-save them: the fixture test says so.
"""

import json
from pathlib import Path

import pytest

from ingestion import chunk
from ingestion.config import PACK_DIR
from ingestion.parse import flat, sha256

FIXTURES = Path(__file__).parent / "fixtures" / "parsed"
EVAL = Path(__file__).resolve().parents[1] / "eval"


def fixture(name):
    saved = json.loads((FIXTURES / name).read_text())
    return PACK_DIR / saved["file"], saved


def chunks_of(name):
    path, saved = fixture(name)
    return chunk.chunk_document(path, saved["result"])


def evidence_for(file):
    out = []
    for line in (EVAL / "qa.jsonl").open():
        for s in json.loads(line)["sources"]:
            if s["file"] == file:
                out += s["evidence"]
    return out


def assert_evidence_whole(chunks, file):
    """Every test-set evidence string for the file sits inside a single chunk, not across two."""
    texts = [flat(c["text"]) for c in chunks]
    evidence = evidence_for(file)
    assert evidence, f"no test-set evidence for {file}"
    for e in evidence:
        assert any(flat(e) in t for t in texts), f"evidence split or lost: {e}"


def assert_well_formed(chunks):
    assert chunks
    for i, c in enumerate(chunks):
        assert c["chunk"] == i
        assert len(c["text"]) <= chunk.MAX_CHARS, f"chunk {i} is {len(c['text'])} chars"
        assert c["text"].strip() and not all(ln.startswith("#") for ln in c["text"].splitlines() if ln.strip()), (
            f"chunk {i} is only headings"
        )
        assert c["page"] >= 1
        assert {"file", "document_number", "title", "doc_type", "revision", "dates", "ocr", "section"} <= set(c)
    assert len({c["id"] for c in chunks}) == len(chunks)


@pytest.mark.parametrize("name", ["smp-rev-b.json", "prestarts-scanned.json"])
def test_fixtures_match_the_pack(name):
    path, saved = fixture(name)
    assert sha256(path.read_bytes()) == saved["sha256"], (
        f"{path.name} changed since {name} was saved: run ingestion.parse, then re-save the fixture"
    )


# --- Table-heavy: the Training Matrix -------------------------------------

MATRIX = PACK_DIR / "Training Matrix 2026 (current).xlsx"


def test_matrix_metadata_comes_from_the_sheet():
    chunks = chunk.chunk_document(MATRIX)
    assert_well_formed(chunks)
    c = chunks[0]
    assert (c["document_number"], c["revision"], c["doc_type"]) == ("IVH-HSE-REG-001", "F", "register")
    assert c["title"] == "Training and Competency Matrix"
    assert not c["ocr"] and c["parser"] == "openpyxl"


def test_matrix_rows_are_whole_under_their_header_with_real_dates():
    chunks = chunk.chunk_document(MATRIX)
    matrix = [c for c in chunks if c["sheet"] == "Matrix"]
    assert len(matrix) >= 2, "15 worker rows should not fit in one chunk"
    for c in matrix:
        assert "ID | Name | Role | Crew / base" in c["text"], "every chunk of the sheet repeats its header row"
        assert "465" not in c["text"] and "471" not in c["text"], "dates must not appear as Excel serial numbers"
    for w in range(1, 16):
        holders = [c for c in matrix if f"\nW{w:02d} | " in c["text"]]
        assert len(holders) == 1, f"W{w:02d} should be in exactly one chunk"
    esposito = next(c for c in matrix if "Daniel Esposito" in c["text"])
    assert "2028-08-14" in esposito["dates"]  # HRWL expiry
    assert "'—' = not held" in matrix[0]["text"] and "\nW01 | " in matrix[0]["text"], (
        "the legend stays with the first rows"
    )


def test_matrix_sheets_are_pages():
    chunks = chunk.chunk_document(MATRIX)
    assert {(c["sheet"], c["page"]) for c in chunks} == {
        ("Matrix", 1),
        ("Task assignments", 2),
        ("Competency rules", 3),
    }
    assert_evidence_whole(chunks, MATRIX.name)


# --- Scanned: the pre-start checklists ------------------------------------


def test_scan_is_flagged_ocr_and_keeps_metadata():
    chunks = chunks_of("prestarts-scanned.json")
    assert_well_formed(chunks)
    assert all(c["ocr"] for c in chunks), "an image-only PDF's text can only have come from OCR"
    c = chunks[0]
    assert (c["document_number"], c["revision"], c["doc_type"]) == ("IVH-HSE-FRM-002", None, "record")
    assert c["title"] == "Vehicle and Plant Pre-start Checklists"


def test_scan_chunks_never_cross_a_page():
    chunks = chunks_of("prestarts-scanned.json")
    assert {c["page"] for c in chunks} == {1, 2}
    page2 = [c for c in chunks if c["page"] == 2]
    assert any("Crimper and hose body secure" in c["text"] for c in page2)
    assert not any("Crimper" in c["text"] for c in chunks if c["page"] == 1)
    # The section that runs onto page 2 restates its heading, and its table keeps its header row.
    first = page2[0]["text"]
    assert first.startswith("# Vehicle and Plant Pre-start Checklists (continued)")
    assert "Check | SMP-201 Mon 26/10" in first


def test_scan_tables_keep_caption_and_dates():
    chunks = chunks_of("prestarts-scanned.json")
    c = chunks[0]
    assert "SMP-301 Crane truck (PL-11) - Ironbark Creek" in c["text"]
    assert "Tyres, wheels, nuts | OK | OK | OK | OK | OK" in c["text"]
    assert {"2026-10-26", "2026-10-30"} <= set(c["dates"])
    assert "<table>" not in c["text"] and "<!--" not in c["text"]
    assert_evidence_whole(chunks, "prestarts scanned.pdf")


# --- Long: Safety Management Plan Rev B -----------------------------------


def test_long_document_splits_by_section():
    chunks = chunks_of("smp-rev-b.json")
    assert_well_formed(chunks)
    assert len(chunks) >= 12
    sections = [c["section"] for c in chunks]
    for n, name in [(1, "Purpose"), (5, "Roles and responsibilities"), (9, "Safe work method statements")]:
        assert f"Safety Management Plan > {n} {name}" in sections
    assert sections[0] == "Safety Management Plan", "repeated title headings are not repeated in the path"
    c = chunks[0]
    assert (c["document_number"], c["revision"], c["doc_type"]) == ("IVH-HSE-PLN-001", "B", "plan")
    assert not c["ocr"]


def test_long_document_loses_no_text():
    path, saved = fixture("smp-rev-b.json")
    chunks = chunk.chunk_document(path, saved["result"])
    joined = flat(" ".join(c["text"] for c in chunks))
    for b in chunk.markdown_blocks(saved["result"]):
        if b.kind == "table":
            for row in [b.header, *b.rows]:
                assert row is None or flat(row) in joined, f"table row lost: {row[:60]}"
        else:
            assert flat(b.text) in joined, f"text lost: {b.text[:60]}"
    assert_evidence_whole(chunks, path.name)


def test_long_document_revision_is_current_not_history():
    """The revision history table lists Rev A first; the document is Rev B."""
    chunks = chunks_of("smp-rev-b.json")
    assert "A | 11/03/2024 | Initial issue" in chunks[0]["text"]
    assert chunks[0]["revision"] == "B"


# --- The pieces -------------------------------------------------------------


def test_find_dates():
    text = "Issued 02/03/2026, review 2027-03-02, expires 14 August 2028 (or 3rd Sept 2029). Not 31/02/2026 or 26/10."
    assert chunk.find_dates(text) == ["2026-03-02", "2027-03-02", "2028-08-14", "2029-09-03"]


def test_numbers_and_revisions():
    assert chunk.find_number("Doc No: IVH-HSE-REG-001   Rev: F") == "IVH-HSE-REG-001"
    assert chunk.find_number("Policy number | SAMPLE-PL-2026-00417") == "SAMPLE-PL-2026-00417"
    assert chunk.find_number('<!-- PageHeader="IVH-HSE-FRM-002 Rev -" -->\nText') == "IVH-HSE-FRM-002"
    assert chunk.find_revision('<!-- PageHeader="IVH-HSE-FRM-002 Rev -" -->') is None
    assert chunk.find_revision("Revision | B\nRevision history\nRev | Date\nA | 2024") == "B"
    assert chunk.find_revision("Version: 3") == "3"
    assert chunk.doc_type("Certificate of Currency", "SAMPLE-WC-1") == "insurance certificate"
    assert chunk.doc_type("Something", "IVH-HSE-SWMS-002") == "swms"
    assert chunk.clean_title("Isaac Valley Hydraulics Pty Ltd – Plant and Equipment Register") == (
        "Plant and Equipment Register"
    )


def test_html_table_becomes_pipe_rows():
    html = (
        "<table><caption>Plant</caption><tr><th>ID</th><th>Due</th></tr>"
        "<tr><td>PL-11</td><td>20/05/2027 &amp; on</td></tr></table>"
    )
    b = chunk.table_block(html, page=1)
    assert (b.caption, b.header, b.rows) == ("Plant", "ID | Due", ["PL-11 | 20/05/2027 & on"])


def test_oversized_table_splits_by_rows_with_header_repeated():
    rows = "".join(f"<tr><td>R{i:03d}</td><td>{'x' * 80}</td></tr>" for i in range(60))
    result = {"content": f"# Big\n\n<table><tr><th>Ref</th><th>Detail</th></tr>{rows}</table>\n", "pages": []}
    pieces = chunk.pieces(chunk.markdown_blocks(result))
    assert len(pieces) >= 3
    seen = []
    for p in pieces:
        assert len(p.text) <= chunk.MAX_CHARS
        assert p.text.startswith("# Big") and "Ref | Detail" in p.text
        seen += [ln[:4] for ln in p.text.splitlines() if ln.startswith("R0")]
    assert seen == [f"R{i:03d}" for i in range(60)], "every row once, in order"


def test_oversized_paragraph_splits_at_sentences():
    para = " ".join(f"Sentence number {i} says something about hydraulic isolation." for i in range(80))
    pieces = chunk.pieces(chunk.markdown_blocks({"content": f"## Long\n\n{para}\n", "pages": []}))
    assert len(pieces) >= 2
    assert all(len(p.text) <= chunk.MAX_CHARS and p.text.startswith("## Long") for p in pieces)
    assert all(p.text.rstrip().endswith(".") for p in pieces), "cut between sentences"


def test_small_sections_merge_within_a_page_only():
    content = "## A\n\nShort.\n\n## B\n\nAlso short.\n<!-- PageBreak -->\n## C\n\nOn page two."
    split = content.index("## C")
    result = {
        "content": content,
        "pages": [
            {"pageNumber": 1, "spans": [{"offset": 0, "length": split}]},
            {"pageNumber": 2, "spans": [{"offset": split, "length": len(content) - split}]},
        ],
    }
    pieces = chunk.pieces(chunk.markdown_blocks(result))
    assert [(p.page, p.text) for p in pieces] == [
        (1, "## A\n\nShort.\n\n## B\n\nAlso short."),
        (2, "## C\n\nOn page two."),
    ]


def test_embedding_text_names_the_document_and_section():
    c = chunks_of("smp-rev-b.json")[1]
    assert chunk.embedding_text(c).startswith(
        "Safety Management Plan (IVH-HSE-PLN-001 Rev B). Section: Safety Management Plan > 1 Purpose.\n\n## 1 Purpose"
    )
