"""IN_PASSPORT numbers Presidio's pattern rejects (first/last digit 0); all numbers synthetic."""

import pytest

from desiredact.core.recognizers import InPassportCueRecognizer

from .conftest import spans

ENTITY = "IN_PASSPORT"


@pytest.fixture(scope="module")
def rec():
    return InPassportCueRecognizer()


@pytest.mark.parametrize(
    "text, expected",
    [
        ("passport J8369850", "J8369850"),  # last digit 0: Presidio's pattern refuses it
        ("passport K0123456", "K0123456"),  # first digit 0
        ("Passport No. D2574140, Address ...", "D2574140"),
        ("My passport number is U8119510, I need a visa", "U8119510"),
        ("mera passport J2788970 pe naam galat hai", "J2788970"),  # Hinglish
        ("J0369854 is my passport", "J0369854"),  # cue after the number
        ("passport J83 69850", "J83 69850"),  # printed with a space
    ],
)
def test_positive(rec, text, expected):
    assert [s for s, _ in spans(rec, text, ENTITY)] == [expected]


@pytest.mark.parametrize(
    "text",
    [
        "J8369850",  # no cue
        "Order J8369850 shipped",
        "passport ka order id J8369850",  # a nearer negative cue
        "passport booking ref K0123456",
        "passport J0000000",  # all zeros
        "passport J836985",  # 6 digits
        "passport J83698501",  # 8 digits
        "passport AJ8369850",  # two letters
    ],
)
def test_negative(rec, text):
    assert spans(rec, text, ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Sir mera naam Tanvika hai, passport J8369850 pe naam ki spelling galat hai", ["J8369850"]),
        ("Passport D9959100 expires on Feb 3, how early can I renew?", ["D9959100"]),
        ("passport J8369854", ["J8369854"]),  # Presidio's match; one span, not two
    ],
)
def test_engine(found, text, expected):
    assert found(text, ENTITY) == expected
