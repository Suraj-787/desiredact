"""Old state-format voter ID numbers (IN_VOTER); all numbers synthetic."""

import pytest

from desiredact.core.recognizers import InVoterOldFormatRecognizer

from .conftest import spans

ENTITY = "IN_VOTER"


@pytest.fixture(scope="module")
def rec():
    return InVoterOldFormatRecognizer()


@pytest.mark.parametrize(
    "value",
    [
        "KA/04/032/123456",
        "MH/12/085/654321",
        "UP/172/356/0012345",  # 3-digit constituency, 7-digit serial
        "TN / 09 / 114 / 223344",  # spaces around the slashes
        "ka/04/032/123456",  # lower case
    ],
)
def test_positive(rec, value):
    assert [s for s, _ in spans(rec, f"card no {value} hai", ENTITY)] == [value]


@pytest.mark.parametrize(
    "text",
    [
        "QQ/04/032/123456",  # not a state code
        "KA/04/032/000000",  # zero serial
        "KA/04/32/123456",  # 2-digit part number
        "KA/04/032/12345",  # 5-digit serial
        "F/04/032/123456",  # one letter
        "KA/04/032/123456/7",  # longer path
        "WP/12/123/2023",  # court-case style: 4-digit year
        "date 12/04/2024",
    ],
)
def test_negative(rec, text):
    assert spans(rec, text, ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("EPIC no KA/04/032/123456 se voter list mein naam check karna hai", ["KA/04/032/123456"]),
        ("Is it safe to share my voter id MH/12/085/654321 with the agent?", ["MH/12/085/654321"]),
        ("My voter id is ABC1234567", ["ABC1234567"]),  # Presidio's national format still works
    ],
)
def test_engine(found, text, expected):
    assert found(text, ENTITY) == expected
