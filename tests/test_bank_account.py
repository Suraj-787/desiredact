"""BANK_ACCOUNT recognizer: context-only detection (all synthetic numbers)."""

import pytest

from desiredact.core.recognizers import BankAccountRecognizer

from .conftest import spans

ENTITY = "BANK_ACCOUNT"


@pytest.fixture(scope="module")
def rec():
    return BankAccountRecognizer()


# --- positives: an account cue is nearest ------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("my account number is 123456789012", "123456789012"),
        ("A/C No: 50100234567890", "50100234567890"),
        ("a/c no. 123456789", "123456789"),  # 9 digits (min)
        ("acc no 123456789012345678", "123456789012345678"),  # 18 digits (max)
        ("acc.no 001234567890", "001234567890"),  # spaCy splits this; we don't
        ("Savings account 3456 7890 1234", "3456 7890 1234"),  # grouped
        ("a/c no 3456 7890 123 mein paise nahi aaye", "3456 7890 123"),  # 4-4-3
        ("the account number 3456 7890 12", "3456 7890 12"),  # 4-4-2
        ("acc no 3456 7890 1, ifsc HDFC0001234", "3456 7890 1"),  # 4-4-1 (9 digits)
        ("beneficiary: 912010012345678, IFSC UTIB0000123", "912010012345678"),
        ("123456789012 is my SBI account", "123456789012"),  # cue after the number
        ("mera khata number 223344556677 hai", "223344556677"),  # Hinglish
        ("Transfer via NEFT to 30012345678", "30012345678"),
        ("bank details: 223344556677 / HDFC0001234", "223344556677"),  # phrase cue
        ("Bank details - 3456 7890 1234", "3456 7890 1234"),
        ("account details 50100234567890, please verify", "50100234567890"),
        ("mere bank details ye hai 30012345678", "30012345678"),
    ],
)
def test_positive(rec, text, expected):
    assert [s for s, _ in spans(rec, text, ENTITY)] == [expected]


def test_engine_detects_with_context(found):
    assert found("Please credit my a/c 50100234567890 today", ENTITY) == ["50100234567890"]


# --- the same digits without account context are never reported --------------------

@pytest.mark.parametrize(
    "text",
    [
        "123456789012",
        "Reference 123456789012 attached",
        "Your parcel 123456789012 is out for delivery",
        "Please call 50100234567890",
        "bank ka helpline 180012345678 busy hai",  # "bank" alone is not an account cue
        "the bank's ticket 556677889900 is closed",
    ],
)
def test_no_context_no_match(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- near-misses -------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "account 12345678",  # 8 digits
        "account 1234 5678",  # 8 digits, grouped
        "account 1234567890123456789",  # 19 digits
        "account 0000000000",  # all one digit
        "account XXXXXX7890",  # masked
        "account 12345678901.50",  # decimal amount
        "account INV-123456789012",
        "account 1,23,45,67,890",  # Indian-format amount
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- hard negatives: a nearer negative cue wins -------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Order ID 4051238877123 for my account",
        "Invoice 202400012345 for account ABC",
        "account balance 123456789",
        "txn id 123456789012 debited from account",
        "Account statement: UTR 312345678901",
        "my account id 123456789 on the app",
        "account linked mobile 9876543210",
        "OTP 482913 for account login",
        "Paid Rs 123456789 into the account",
        "On 12/03/2024 the account was opened",
    ],
)
def test_hard_negative(found, text):
    assert found(text, ENTITY) == []
