"""The scorer (eval/metrics.py) on a tiny hand-made example whose answers were worked out by hand."""

import pytest

from eval.metrics import confusion, evaluate, score_message


def _span(text, sub, label, nth=1):
    pos = -1
    for _ in range(nth):
        pos = text.index(sub, pos + 1)
    return (pos, pos + len(sub), label)


T1 = "PAN ABCPK1234F call 98450 12345 order 9845012345"
T2 = "Mail rahul.v@gmail.com"
T3 = "order 9845012345 for Rs 499"
T4 = "Track EE123456789IN"
T5 = "call 98450 12345"

RECORDS = [
    {"text": T1, "kind": "positive", "entities": [
        {"start": 4, "end": 14, "label": "IN_PAN"}, {"start": 20, "end": 31, "label": "IN_PHONE"}]},
    {"text": T2, "kind": "positive", "entities": [{"start": 5, "end": 22, "label": "EMAIL_ADDRESS"}]},
    {"text": T3, "kind": "hard_negative", "entities": []},
    {"text": T4, "kind": "hard_negative", "entities": []},
    {"text": T5, "kind": "positive", "entities": [{"start": 5, "end": 16, "label": "IN_PHONE"}]},
]
PREDS = [
    [_span(T1, "ABCPK1234F", "IN_PAN"),        # exact, right label
     _span(T1, "98450", "IN_PHONE"),           # covers half the phone: still leaks -> miss
     _span(T1, "9845012345", "IN_PHONE")],     # order number: false alarm
    [_span(T2, "rahul.v@gmail.com", "UPI_ID")],  # hidden, wrong label
    [_span(T3, "9845012345", "IN_PHONE")],     # false alarm in a hard negative
    [],
    [_span(T5, "98450", "IN_PHONE"),           # two spans that together hide the phone;
     _span(T5, "12345", "BANK_ACCOUNT")],      # the space between them is not alnum
]


@pytest.fixture(scope="module")
def result():
    return evaluate(RECORDS, PREDS)


def test_offsets_of_the_example_are_right():
    assert T1[4:14] == "ABCPK1234F" and T1[20:31] == "98450 12345"
    assert T2[5:22] == "rahul.v@gmail.com" and T5[5:16] == "98450 12345"


def test_micro_hidden(result):
    rep, _ = result
    # gold: PAN ok, phone(T1) partial -> miss, e-mail ok, phone(T5) ok by two spans -> 3/4
    assert (rep.hidden_micro.tp_gold, rep.hidden_micro.n_gold) == (3, 4)
    # preds: PAN ok, half-phone ok, order no, UPI-on-email ok, T3 no, T5 x2 ok -> 5/7
    assert (rep.hidden_micro.tp_pred, rep.hidden_micro.n_pred) == (5, 7)
    assert rep.hidden_micro.recall == pytest.approx(0.75)
    assert rep.hidden_micro.precision == pytest.approx(5 / 7)
    assert rep.hidden_micro.f1 == pytest.approx(2 * (5 / 7) * 0.75 / (5 / 7 + 0.75))


def test_micro_typed(result):
    rep, _ = result
    # gold: only the PAN is covered by its own label -> 1/4
    assert (rep.typed_micro.tp_gold, rep.typed_micro.n_gold) == (1, 4)
    # preds: PAN, half-phone(T1), phone(T5) overlap gold of their own label -> 3/7
    assert (rep.typed_micro.tp_pred, rep.typed_micro.n_pred) == (3, 7)


def test_per_type_typed(result):
    rep, _ = result
    t = rep.typed
    assert (t["IN_PAN"].precision, t["IN_PAN"].recall, t["IN_PAN"].f1) == (1.0, 1.0, 1.0)
    assert (t["IN_PHONE"].precision, t["IN_PHONE"].recall, t["IN_PHONE"].f1) == (0.5, 0.0, 0.0)
    assert (t["EMAIL_ADDRESS"].precision, t["EMAIL_ADDRESS"].recall, t["EMAIL_ADDRESS"].f1) == (None, 0.0, 0.0)
    assert (t["UPI_ID"].precision, t["UPI_ID"].recall, t["UPI_ID"].f1) == (0.0, None, None)
    assert t["BANK_ACCOUNT"].precision == 0.0


def test_per_type_hidden_counts_hits_under_the_gold_type(result):
    rep, _ = result
    h = rep.hidden
    # phone preds: T1 half (hit), T1 order (FA), T3 (FA), T5 phone (hit), T5 BANK_ACCOUNT (hit) -> 3/5
    assert (h["IN_PHONE"].tp_pred, h["IN_PHONE"].n_pred) == (3, 5)
    assert h["IN_PHONE"].recall == 0.5
    assert h["IN_PHONE"].f1 == pytest.approx(2 * 0.6 * 0.5 / 1.1)
    assert (h["EMAIL_ADDRESS"].precision, h["EMAIL_ADDRESS"].recall) == (1.0, 1.0)
    assert "UPI_ID" not in h and "BANK_ACCOUNT" not in h


def test_hard_negative_rate(result):
    rep, _ = result
    assert (rep.hard_negative_with_false_redaction, rep.hard_negative_messages) == (1, 2)
    assert rep.hard_negative_fp_rate == 0.5


def test_macro_f1(result):
    rep, _ = result
    assert rep.macro_f1("typed", ["IN_PAN", "IN_PHONE", "EMAIL_ADDRESS"]) == pytest.approx(1 / 3)
    assert rep.macro_f1("typed", ["UPI_ID"]) is None


def test_confusion(result):
    rep, per_msg = result
    c = confusion(RECORDS, per_msg)
    assert c[("IN_PAN", "ok")] == 1
    assert c[("IN_PHONE", "partial")] == 1
    assert c[("EMAIL_ADDRESS", "as UPI_ID")] == 1
    assert c[("IN_PHONE", "as BANK_ACCOUNT")] == 1


def test_perfect_and_empty_predictions():
    rep, _ = evaluate(RECORDS, [[(e["start"], e["end"], e["label"]) for e in r["entities"]] for r in RECORDS])
    assert rep.typed_micro.f1 == 1.0 and rep.hard_negative_fp_rate == 0.0
    rep, _ = evaluate(RECORDS, [[] for _ in RECORDS])
    assert rep.typed_micro.recall == 0.0 and rep.typed_micro.precision is None and rep.typed_micro.f1 == 0.0


def test_span_wider_than_gold_counts_as_hidden():
    m = score_message("pay +91 98450 12345 now", [(4, 19, "IN_PHONE")], [(0, 23, "IN_PHONE")])
    assert m.gold_hidden == [True] and m.pred_typed == [True]


def test_mismatched_lengths_raise():
    with pytest.raises(ValueError):
        evaluate(RECORDS, [])
