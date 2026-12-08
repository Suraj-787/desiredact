"""eval/markup_to_jsonl.py: inline [[LABEL:value]] markup -> gold JSONL. All lines are made up."""

import json

import pytest

from eval.gold import load_jsonl, validate_record
from eval.markup_to_jsonl import MarkupError, convert, main, parse_line


def test_single_entity_exact_span():
    text, ents = parse_line("mera PAN [[IN_PAN:ABCPK1234F]] hai")
    assert text == "mera PAN ABCPK1234F hai"
    assert ents == [{"label": "IN_PAN", "text": "ABCPK1234F", "start": 9, "end": 19}]
    assert text[9:19] == "ABCPK1234F"


def test_several_entities_offsets_shift_correctly():
    line = "[[PERSON:Ritu Shetty]] ka UPI [[UPI_ID:ritu.s@ybl]], phone [[IN_PHONE:+91 98450 12345]]."
    text, ents = parse_line(line)
    assert text == "Ritu Shetty ka UPI ritu.s@ybl, phone +91 98450 12345."
    for e in ents:
        assert text[e["start"]:e["end"]] == e["text"]
    assert [e["label"] for e in ents] == ["PERSON", "UPI_ID", "IN_PHONE"]


def test_value_may_contain_colon_and_single_brackets_stay_literal():
    text, ents = parse_line("note [x] then [[EMAIL_ADDRESS:a:b@example.com]] ok")
    assert text == "note [x] then a:b@example.com ok"
    assert ents[0]["text"] == "a:b@example.com"


def test_backslash_n_becomes_newline_inside_text_and_value():
    text, ents = parse_line(r"Name: [[PERSON:Kavya Rao]]\nA/c: [[BANK_ACCOUNT:3398 1204\n5567]]")
    assert text == "Name: Kavya Rao\nA/c: 3398 1204\n5567"
    acc = ents[1]
    assert text[acc["start"]:acc["end"]] == "3398 1204\n5567"


@pytest.mark.parametrize(
    "line, fragment",
    [
        ("PAN [[IN_PAN:ABCPK1234F hai", "without a closing"),
        ("PAN IN_PAN:ABCPK1234F]] hai", "without a matching"),
        ("PAN [[IN_PAN ABCPK1234F]] hai", "missing ':'"),
        ("PAN [[IN_PAN:]] hai", "empty IN_PAN"),
        ("PAN [[IN_PAN: ABCPK1234F]] hai", "spaces at its start or end"),
        ("PAN [[IN_PAN:ABC[[PERSON:x]]]] hai", "inside another"),
        ("PAN [[PAN:ABCPK1234F]] hai", "unknown label 'PAN'"),
        ("PAN [[in_pan:ABCPK1234F]] hai", "did you mean IN_PAN"),
        ("card [[CREDIT_CARD:4111111111111111]]", "not scored by the eval"),
    ],
)
def test_malformed_markup_raises(line, fragment):
    with pytest.raises(MarkupError) as ei:
        parse_line(line)
    assert fragment in str(ei.value)


def test_errors_never_echo_the_value():
    for line in ("[[ABCPK1234F:IN_PAN]]", "[[Ritu Shetty:PERSON]]", "[[IN_PAN: ABCPK1234F]]"):
        with pytest.raises(MarkupError) as ei:
            parse_line(line)
        msg = str(ei.value)
        assert "ABCPK1234F" not in msg and "Ritu" not in msg, msg


def test_convert_comments_blank_lines_kind_lang_and_line_numbers():
    lines = [
        "# held-out set, all values made up\n",
        "\n",
        "my PAN is [[IN_PAN:ABCPK1234F]]\n",
        "# lang: hinglish\n",
        "order 7012384459 abhi tak nahi aaya, mail [[EMAIL_ADDRESS:support@example.in]]\n",
        "   # indented comment\n",
        "koi PII nahi, OTP 482913 hai\n",
    ]
    recs, problems = convert(lines, prefix="hw")
    assert problems == []
    assert [r["id"] for r in recs] == ["hw-0001", "hw-0002", "hw-0003"]
    assert [r["src_line"] for r in recs] == [3, 5, 7]
    assert [r["lang"] for r in recs] == ["en", "hinglish", "hinglish"]
    assert [r["kind"] for r in recs] == ["positive", "hard_negative", "hard_negative"]
    assert recs[2]["entities"] == []
    assert all(validate_record(r) == [] for r in recs)


def test_convert_reports_every_bad_line_with_its_number():
    lines = [
        "ok [[PERSON:Asha]]\n",
        "bad [[PERSON:Asha\n",
        "# lang: tamil\n",
        "also bad [[FOO:bar]]\n",
        "fine again\n",
    ]
    recs, problems = convert(lines)
    assert len(problems) == 3
    assert problems[0].startswith("line 2, col 5:")
    assert problems[1].startswith("line 3:") and "tamil" in problems[1]
    assert problems[2].startswith("line 4, col 12:")
    assert [r["src_line"] for r in recs] == [1, 5]


def test_main_writes_jsonl_and_refuses_on_problems(tmp_path, capsys):
    src = tmp_path / "msgs.txt"
    src.write_text("mera UPI [[UPI_ID:ritu.s@ybl]] hai\nplain line\n", encoding="utf-8")
    assert main([str(src)]) == 0
    out = tmp_path / "msgs.jsonl"
    recs = load_jsonl(out)
    assert recs[0]["entities"] == [{"label": "UPI_ID", "text": "ritu.s@ybl", "start": 9, "end": 19}]
    assert json.loads(out.read_text(encoding="utf-8").splitlines()[1])["kind"] == "hard_negative"

    bad = tmp_path / "bad.txt"
    bad.write_text("x [[IN_PAN:ABCPK1234F\n", encoding="utf-8")
    assert main([str(bad), "-o", str(tmp_path / "bad.jsonl")]) == 1
    assert not (tmp_path / "bad.jsonl").exists()
    err = capsys.readouterr().err
    assert "line 1, col 3" in err and "ABCPK1234F" not in err
