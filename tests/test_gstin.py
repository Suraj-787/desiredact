"""IN_GSTIN with the check character (synthetic GSTINs; PAN parts are made up)."""

import pytest

from desiredact.core.recognizers import InGstinChecksumRecognizer
from desiredact.core.recognizers.gstin import gstin_check_char, gstin_check_ok

from .conftest import spans

ENTITY = "IN_GSTIN"
VALID = "29ABCPK1234F1Z1"  # check character computed below
WRONG_CHECK = "29ABCPK1234F1Z5"


def test_check_char():
    assert gstin_check_char(VALID[:14]) == "1"
    assert gstin_check_ok(VALID)
    assert gstin_check_ok(VALID.lower())
    assert not gstin_check_ok(WRONG_CHECK)
    assert not gstin_check_ok("29ABCPK1234F1Z")  # 14 chars


def test_every_single_character_typo_is_caught():
    # mod-36 with weights 1/2 detects every substitution of a single character
    for i in range(14):
        for ch in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if ch != VALID[i]:
                assert not gstin_check_ok(VALID[:i] + ch + VALID[i + 1 :])


@pytest.fixture(scope="module")
def rec():
    return InGstinChecksumRecognizer()


def test_valid_full_score(rec):
    assert spans(rec, f"vendor {VALID}", ENTITY) == [(VALID, pytest.approx(1.0))]


def test_wrong_check_char_scores_below_threshold(rec):
    assert spans(rec, f"vendor {WRONG_CHECK}", ENTITY) == [(WRONG_CHECK, pytest.approx(0.4))]


@pytest.mark.parametrize(
    "text, expected",
    [
        (f"vendor code {VALID} on the bill", [VALID]),  # valid: no cue needed
        (f"GSTIN: {WRONG_CHECK}", [WRONG_CHECK]),  # typo next to a GST cue: still hidden
        (f"GST number {WRONG_CHECK} wale vendor ko bhejna hai", [WRONG_CHECK]),
        (f"vendor code {WRONG_CHECK} on the bill", []),  # wrong check, no cue: not a GSTIN
        (f"our gstin is {VALID.lower()}", [VALID.lower()]),
    ],
)
def test_engine(found, text, expected):
    assert found(text, ENTITY) == expected
