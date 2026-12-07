"""IFSC recognizer: positives, near-misses, context behaviour, hard negatives (all synthetic)."""

import pytest

from desiredact.core.recognizers import IfscRecognizer

from .conftest import spans

ENTITY = "IFSC"


@pytest.fixture(scope="module")
def rec():
    return IfscRecognizer()


# --- recognizer-level positives ---------------------------------------------

@pytest.mark.parametrize(
    "text, expected, score",
    [
        ("HDFC0001234", "HDFC0001234", 0.85),
        ("use SBIN0012345 for NEFT", "SBIN0012345", 0.85),
        ("icic0000104", "icic0000104", 0.85),  # lower-case typed by user
        ("SBIN0RRDCGB", "SBIN0RRDCGB", 0.85),  # alphabetic branch code
        ("UTIB0000A12.", "UTIB0000A12", 0.85),
        ("ZXQW0A1B2C3", "ZXQW0A1B2C3", 0.4),  # unknown bank -> low, needs context
    ],
)
def test_positive(rec, text, expected, score):
    results = spans(rec, text, ENTITY)
    assert {s for s, _ in results} == {expected}
    assert max(sc for _, sc in results) == pytest.approx(score)


# --- near-misses -------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "HDFC1001234",  # 5th char must be 0
        "HDFC000123",  # 10 chars
        "HDFC00012345",  # 12 chars
        "HDF00001234",  # 3-letter bank code
        "HDFC0001234X",  # embedded in a longer token
        "XHDFC0001234",
        "HD1C0001234",  # digit in bank code
        "HDFC-0001234",
        "HDFC 0001234",
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- engine-level: context decides for unknown bank prefixes ------------------

@pytest.mark.parametrize(
    "text",
    [
        "IFSC code is ZXQW0A1B2C3",
        "branch: ZXQW0A1B2C3",
        "send via NEFT to ZXQW0A1B2C3",
        "ZXQW0A1B2C3 is my IFSC",  # context after the entity
    ],
)
def test_unknown_prefix_with_context_is_detected(found, text):
    assert found(text, ENTITY) == ["ZXQW0A1B2C3"]


@pytest.mark.parametrize(
    "text",
    [
        "Order ZXQW0A1B2C3 shipped today",
        "Your tracking id is ZXQW0A1B2C3",
        "Ref ZXQW0A1B2C3",
    ],
)
def test_unknown_prefix_without_context_is_not_detected(found, text):
    assert found(text, ENTITY) == []


@pytest.mark.parametrize(
    "text",
    [
        "Use HDFC0001234 for the transfer",
        "Account at SBIN0012345, name Ritvik",
        "mera ifsc kkbk0000958 hai",  # Hinglish, lower-case
    ],
)
def test_known_bank_detected_without_context(found, text):
    assert len(found(text, ENTITY)) == 1


def test_context_word_inside_upi_does_not_boost(found):
    # 'bank' must match as a whole word only, not inside 'okhdfcbank'
    assert found("pay ravi@okhdfcbank ZXQW0A1B2C3", ENTITY) == []


# --- hard negatives ----------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Invoice INV-2024-000123 dated 12/03/2024 for Rs 45,000",
        "My PAN is ABCPK1234F",
        "GSTIN 29ABCPK1234F1Z5",
        "Order ID 4051238877 placed on 2024-11-02",
        "OTP is 482913, valid 10 minutes",
        "Price: INR 1,299.00 incl. GST",
        "Bank holiday on 15/08/2025",
        "Vehicle KA01AB1234 at the bank branch",
    ],
)
def test_hard_negative(found, text):
    assert found(text, ENTITY) == []
