"""Tests that the evaluation data agrees with the committed pack (#7, #9)."""

import csv
import json

import build_qa
import pytest

ROOT = build_qa.ROOT


def test_qa_set_validates_against_built_pack(tmp_path, monkeypatch, capsys):
    out = tmp_path / "qa.jsonl"
    monkeypatch.setattr(build_qa, "OUT", out)
    assert build_qa.main() == 0, capsys.readouterr().out
    committed = (ROOT / "eval" / "qa.jsonl").read_text()
    assert out.read_text() == committed, "eval/qa.jsonl is stale: run eval/build_qa.py and commit it"


@pytest.fixture(scope="module")
def qa_rows():
    return [json.loads(line) for line in (ROOT / "eval" / "qa.jsonl").open()]


def test_gate1_subset(qa_rows):
    gate = [r for r in qa_rows if r["gate1"]]
    assert len(gate) == 20
    assert sum(not r["answerable"] for r in gate) == 3


def test_every_defect_has_a_question(qa_rows):
    defects = {r["id"] for r in csv.DictReader((ROOT / "eval" / "defects.csv").open())}
    asked = {d for r in qa_rows for d in r["defects"]}
    assert defects <= asked, f"defects with no question: {sorted(defects - asked)}"


def test_defect_files_exist_unless_missing():
    pack = ROOT / "data" / "synthetic"
    for row in csv.DictReader((ROOT / "eval" / "defects.csv").open()):
        exists = (pack / row["file"]).exists()
        if row["expected_status"] == "Missing":
            assert not exists, f"{row['id']}: {row['file']} should be absent from the pack"
        else:
            assert exists, f"{row['id']}: {row['file']} is not in the pack"
