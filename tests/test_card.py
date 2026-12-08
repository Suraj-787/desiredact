"""CREDIT_CARD: Luhn-valid numbers need card grouping or a card cue (test card numbers only)."""

import pytest

ENTITY = "CREDIT_CARD"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("card 4111 1111 1111 1111 expires 12/27", "4111 1111 1111 1111"),
        ("4111 1111 1111 1111", "4111 1111 1111 1111"),  # grouped like a card: no cue needed
        ("5555-5555-5555-4444 is the one", "5555-5555-5555-4444"),
        ("3782 822463 10005", "3782 822463 10005"),  # Amex 4-6-5
        ("credit card no 4111111111111111", "4111111111111111"),  # contiguous + card cue
        ("mera debit card 5555555555554444 block karo", "5555555555554444"),
        ("4111111111111111 is my visa", "4111111111111111"),  # cue after the number
    ],
)
def test_card_detected(found, text, expected):
    assert found(text, ENTITY) == [expected]


@pytest.mark.parametrize(
    "text",
    [
        "4111111111111111",  # Luhn-valid but contiguous and no cue
        "My order 4111111111111111 hasn't arrived",
        "order 4111 1111 1111 1111",  # grouped, but the nearest cue is negative
        "tracking no 5555555555554444",
        "txn 3782 822463 10005 failed",
        "4111-1111 1111-1111",  # mixed separators: not a printed card
    ],
)
def test_luhn_number_without_card_shape_or_cue(found, text):
    assert found(text, ENTITY) == []


def test_account_cue_hands_it_to_bank_account(detect):
    assert detect("account 4111 1111 1111 1111") == [("BANK_ACCOUNT", "4111 1111 1111 1111")]
