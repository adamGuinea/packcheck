"""Tests for ingestion parsing (#10). No network: Document Intelligence is faked."""

import json

import pytest

from ingestion import config, parse

RESULT = {
    "content": "# Title\n\nSome text " * 20,
    "pages": [
        {"words": [{"content": "a", "confidence": 0.99}, {"content": "b", "confidence": 0.7}]},
        {"words": [{"content": "c", "confidence": 0.95}]},
    ],
    "tables": [{}, {}],
}


class FakePoller:
    def __init__(self, result):
        self._result = result

    def result(self):
        class R:
            def as_dict(inner):
                return self._result

        return R()


class FakeClient:
    def __init__(self, result=RESULT, error=None):
        self.calls = 0
        self.result, self.error = result, error

    def begin_analyze_document(self, model, body, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return FakePoller(self.result)


def test_summarise_counts_pages_tables_and_confidence():
    s = parse.summarise(RESULT)
    assert (s["pages"], s["tables"], s["words"]) == (2, 2, 3)
    assert s["mean_confidence"] == pytest.approx(0.88, abs=0.001)
    assert s["low_confidence_words"] == 1
    assert s["chars_per_page"] == len(RESULT["content"]) // 2


def test_flags():
    assert parse.flags({"chars_per_page": 50, "mean_confidence": 0.99}) == ["little text"]
    assert parse.flags({"chars_per_page": 900, "mean_confidence": 0.85}) == ["low OCR confidence"]
    assert parse.flags({"chars_per_page": 900, "mean_confidence": None}) == []


def test_ocr_check_ignores_whitespace_case_and_dash_type():
    content = "Licence classes: VC - Vehicle loading crane\nExpiry date 14/08/2028"
    found, missing = parse.ocr_check(content, {"VC – Vehicle loading crane", "expiry date", "14/08/2029"})
    assert found == 2
    assert missing == ["14/08/2029"]


@pytest.fixture
def cache(tmp_path, monkeypatch):
    folder = tmp_path / "parsed"
    monkeypatch.setattr(parse, "CACHE_DIR", folder)
    return folder


def test_parse_file_caches_by_content(cache, tmp_path):
    doc = tmp_path / "doc.pdf"
    doc.write_bytes(b"%PDF-1.7 fake")
    client = FakeClient()

    first = parse.parse_file(client, doc, "prebuilt-layout", force=False)
    assert first["status"] == "ok" and first["billed"] and client.calls == 1
    saved = json.loads((cache / first["cache"]).read_text())
    assert saved["sha256"] == first["sha256"] and saved["result"] == RESULT

    second = parse.parse_file(client, doc, "prebuilt-layout", force=False)
    assert not second["billed"] and client.calls == 1, "an unchanged file must not be parsed (billed) again"

    forced = parse.parse_file(client, doc, "prebuilt-layout", force=True)
    assert forced["billed"] and client.calls == 2


def test_parse_file_records_failures(cache, tmp_path):
    doc = tmp_path / "bad.pdf"
    doc.write_bytes(b"%PDF-1.7 broken")
    entry = parse.parse_file(FakeClient(error=RuntimeError("service unavailable")), doc, "prebuilt-layout", False)
    assert entry["status"] == "failed"
    assert "service unavailable" in entry["error"]
    assert not cache.exists() or not list(cache.iterdir()), "a failed parse must not be cached"


def test_pack_files_skip_readme():
    names = {p.name for p in config.pack_files()}
    assert "README.md" not in names
    assert "IVH SMP Rev B FINAL.docx" in names


def test_settings_require_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)  # no .env there
    for k in ("AZURE_STORAGE_ACCOUNT_URL", "AZURE_STORAGE_CONTAINER", "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(config.SettingsError, match="AZURE_STORAGE_ACCOUNT_URL"):
        config.Settings.load()
