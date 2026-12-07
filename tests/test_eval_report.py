"""Helpers of eval/run_eval.py that do not need the NLP models."""

from eval.run_eval import CONTEXT_LABELS, LABEL_MAP, drop_context, masked_snippet, shape
from eval.gold import LABELS


def test_shape_masks_values_but_keeps_format():
    assert shape("ABCPK1234F") == "XXXXX9999X"
    assert shape("+91 98450-12345") == "+99 99999-99999"
    assert shape("ritu.s@ybl") == "xxxx.x@xxx"
    assert shape("ಕಾವ್ಯ ಶೆಟ್ಟಿ") == "***** ******"


def test_masked_snippet_hides_every_gold_value():
    rec = {"text": "PAN ABCPK1234F, call 9845012345 now",
           "entities": [{"start": 4, "end": 14}, {"start": 21, "end": 31}]}
    s = masked_snippet(rec, 21, 31)
    assert "ABCPK1234F" not in s and "9845012345" not in s
    assert "⟦9999999999⟧" in s and "XXXXX9999X" in s


def test_false_positive_snippet_shows_the_predicted_text():
    rec = {"text": "mera naam galat hai, PAN ABCPK1234F", "entities": [{"start": 25, "end": 35}]}
    s = masked_snippet(rec, 5, 9, mask_focus=False)
    assert "⟦naam⟧" in s and "ABCPK1234F" not in s


def test_label_space():
    assert set(LABEL_MAP.values()) <= set(LABELS)
    assert not CONTEXT_LABELS & set(LABELS)
    spans = [(0, 4, "DATE_TIME"), (5, 9, "PERSON"), (10, 12, "LOCATION"), (13, 20, "US_SSN")]
    assert drop_context(spans) == [(5, 9, "PERSON"), (13, 20, "US_SSN")]
