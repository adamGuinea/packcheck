"""Tests for the messy pack: scans, phone photos and duplicates (#8)."""

import csv

import build
import pytest
from PIL import Image
from pypdf import PdfReader

PACK = build.OUT
_, DOCS = build.load_register()
BY_ID = {d["id"]: d for d in DOCS}
MESS = build.load_mess()


@pytest.mark.parametrize("scan", MESS["scans"], ids=lambda s: s["doc"])
def test_scans_have_no_text_layer(scan, tmp_path):
    path = PACK / BY_ID[scan["doc"]]["file"]
    pages = PdfReader(str(path)).pages
    assert all(not (p.extract_text() or "").strip() for p in pages), f"{path.name} still has a text layer"
    digital = PdfReader(str(build.digital_pdf(scan["doc"], tmp_path / "digital.pdf"))).pages
    assert len(pages) == len(digital), "a scan must keep the page count, so page citations still hold"


@pytest.mark.parametrize("photo", MESS["photos"], ids=lambda p: p["file"])
def test_photos_are_phone_jpegs(photo):
    with Image.open(PACK / photo["file"]) as img:
        assert img.format == "JPEG"
        assert min(img.size) >= 1000, "too small to be readable"


@pytest.mark.parametrize("copy", MESS["copies"], ids=lambda c: c["file"])
def test_copies_are_byte_identical(copy):
    original = PACK / BY_ID[copy["doc"]]["file"]
    assert (PACK / copy["file"]).read_bytes() == original.read_bytes()


def test_licence_expiry_needs_ocr():
    """D08: the only copy of the high risk work licence is a scan."""
    rows = {r["id"]: r for r in csv.DictReader((build.ROOT / "eval" / "defects.csv").open())}
    assert rows["D08"]["ocr"] == "yes"
    assert rows["D08"]["file"] == BY_ID["cert-hrwl-esposito"]["file"]


def test_pack_has_no_unexpected_files():
    expected = {d["file"] for d in DOCS} | {p["file"] for p in MESS["photos"]} | {c["file"] for c in MESS["copies"]}
    expected |= {"README.md"}
    removed = {BY_ID["swms-confined-space"]["file"]}  # D05
    assert {f.name for f in PACK.iterdir()} == expected - removed
