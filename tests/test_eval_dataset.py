"""Checks on the synthetic evaluation set (eval/generate_dataset.py) and the gold format."""

import re
from collections import Counter
from pathlib import Path

import pytest

from eval import generate_dataset as gd
from eval.gold import LABELS, fill_offsets, load_jsonl, validate_record

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def records():
    return gd.generate()


def test_every_gold_span_matches_its_text(records):
    for r in records:
        for e in r["entities"]:
            assert r["text"][e["start"]:e["end"]] == e["text"], (r["id"], e["label"])
        for n in r["negatives"]:
            assert r["text"][n["start"]:n["end"]] == n["text"], (r["id"], n["type"])
        assert validate_record(r) == [], r["id"]


def test_committed_file_is_valid_and_matches_generator(records):
    path = ROOT / "eval" / "data" / "synthetic.jsonl"
    on_disk = load_jsonl(path)
    assert all(validate_record(r) == [] for r in on_disk)
    assert on_disk == records, "eval/data/synthetic.jsonl is stale: re-run python -m eval.generate_dataset"


def test_generation_is_deterministic(records):
    assert gd.generate() == records
    assert gd.generate(seed=1) != records


def test_size_mix_and_label_support(records):
    assert len(records) == 500
    kinds = Counter(r["kind"] for r in records)
    assert kinds["hard_negative"] == 150
    langs = Counter(r["lang"] for r in records)
    assert langs["hinglish"] >= 100 and langs["kn"] >= 5 and langs["hi"] >= 5
    labels = Counter(e["label"] for r in records for e in r["entities"])
    assert set(labels) == set(LABELS)
    assert min(labels.values()) >= 30


def test_hard_negatives_only_hold_emails(records):
    for r in records:
        if r["kind"] == "hard_negative":
            assert {e["label"] for e in r["entities"]} <= {"EMAIL_ADDRESS"}, r["id"]
            assert r["negatives"] or r["entities"], r["id"]


def test_check_digits(records):
    digits = lambda s: re.sub(r"\D", "", s)
    for r in records:
        for e in r["entities"]:
            if e["label"] == "IN_AADHAAR":
                d = digits(e["text"])
                assert len(d) == 12 and d[0] in "23456789" and gd.verhoeff_valid(d)
            if e["label"] == "IN_GSTIN":
                g = e["text"].upper()
                assert gd.gstin_check_char(g[:14]) == g[14]
        for n in r["negatives"]:
            if n["type"] == "BAD_AADHAAR_12":
                d = digits(n["text"])
                assert len(d) == 12 and not gd.verhoeff_valid(d)


def test_checksum_reference_values():
    assert gd.verhoeff_check_digit("236") == "3"          # textbook Verhoeff example
    assert gd.verhoeff_valid("2363") and not gd.verhoeff_valid("2364")
    assert gd.gstin_check_char("27AAPFU0939F1Z") == "V"   # GSTN documentation example
    assert gd.isbn13_check_digit("978030640615") == "7"   # ISBN 978-0-306-40615-7


def test_generator_is_independent_of_desiredact():
    src = (ROOT / "eval" / "generate_dataset.py").read_text()
    imports = [line for line in src.splitlines() if re.match(r"\s*(from|import)\s", line)]
    assert not any("desiredact" in line for line in imports)


def test_fill_offsets_finds_nth_occurrence():
    rec = {"id": "x", "kind": "positive", "text": "call 98450 12345 or 98450 12345",
           "entities": [{"label": "IN_PHONE", "text": "98450 12345", "occurrence": 2}]}
    fill_offsets(rec)
    assert rec["entities"][0]["start"] == 20 and validate_record(rec) == []


def test_validator_catches_bad_spans():
    rec = {"id": "x", "kind": "positive", "text": "PAN ABCPK1234F",
           "entities": [{"start": 3, "end": 14, "label": "IN_PAN", "text": " ABCPK1234F"}]}
    assert any("whitespace" in e for e in validate_record(rec))
    rec["entities"][0].update(start=4, text="ABCPK1234X")
    assert any("gold text" in e for e in validate_record(rec))
