"""IN_PHONE recognizer: positives, near-misses, hard negatives (all synthetic numbers)."""

import pytest

from desiredact.core.recognizers import InPhoneRecognizer

from .conftest import spans

ENTITY = "IN_PHONE"


@pytest.fixture(scope="module")
def rec():
    return InPhoneRecognizer()


# --- positives (recognizer level) -------------------------------------------------

@pytest.mark.parametrize(
    "text, expected, score",
    [
        ("call +91 9876543210", "+91 9876543210", 0.85),
        ("call +919876543210", "+919876543210", 0.85),
        ("call +91-98765-43210", "+91-98765-43210", 0.85),
        ("call +91 98765 43210 today", "+91 98765 43210", 0.85),
        ("(+91) 9876543210", "(+91) 9876543210", 0.85),
        ("0091 9876543210", "0091 9876543210", 0.85),
        ("+91 9876 543 210", "+91 9876 543 210", 0.85),
        ("ph 09876543210", "09876543210", 0.7),
        ("ph 0 98765 43210", "0 98765 43210", 0.7),
        ("my number is 9876543210", "9876543210", 0.6),
        ("mob: 98765-43210.", "98765-43210", 0.6),
        ("whatsapp 987-654-3210", "987-654-3210", 0.6),
        ("bhai 7012345678 pe call kar", "7012345678", 0.6),  # Hinglish
        ("6123456789", "6123456789", 0.6),  # lowest valid leading digit
    ],
)
def test_positive(rec, text, expected, score):
    results = spans(rec, text, ENTITY)
    assert [s for s, _ in results] == [expected]
    assert results[0][1] == pytest.approx(score)


def test_two_numbers(rec):
    text = "office 9876543210, home 8765432109"
    assert [s for s, _ in spans(rec, text, ENTITY)] == ["9876543210", "8765432109"]


def test_landline_needs_context(found):
    assert found("Landline: 080-23456789", ENTITY) == ["080-23456789"]
    assert found("call the office on 011 23456789", ENTITY) == ["011 23456789"]
    assert found("Ref 080-23456789 attached", ENTITY) == []
    assert found("080-23456789", ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("phone 0821 234 5678.", "0821 234 5678"),  # 4-digit STD, grouped subscriber
        ("contact person: Dr. Rao, 040 4449 2591", "040 4449 2591"),
        ("call (080) 2345 6789", "(080) 2345 6789"),
        ("tel 0484-2345678", "0484-2345678"),
        ("office +91 80 2345 6789", "+91 80 2345 6789"),  # country code, no trunk 0
        ("clinic: +91-821-2345678", "+91-821-2345678"),
        ("fax 0091 80 23456789", "0091 80 23456789"),
        ("call 91 80 2345 6789", "91 80 2345 6789"),
    ],
)
def test_landline_forms(found, text, expected):
    assert found(text, ENTITY) == [expected]


@pytest.mark.parametrize(
    "text",
    [
        "+91 80 2345 678",  # 9 national digits
        "office 0821 234 56789",  # 12 digits with the trunk 0
        "ref 0821 234 5678",  # negative cue
        "0221 234 5678",  # trunk landline, no cue (STD 022: not a mobile shape)
        "call 91 80 2345 67890",  # 11 national digits
        "price 0123 4567 890",  # STD cannot start with 0
    ],
)
def test_landline_near_miss(found, text):
    assert found(text, ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("mobile 91 98765 43210", "91 98765 43210"),  # "91" stays inside the span
        ("whatsapp 91-9876543210", "91-9876543210"),
        ("mob 919876543210", "919876543210"),
        ("Text me on +91 98765 43210", "+91 98765 43210"),
    ],
)
def test_country_code_inside_span(found, text, expected):
    assert found(text, ENTITY) == [expected]


@pytest.mark.parametrize("text", ["919876543210", "Order 91 98765 43210", "txn 919876543210"])
def test_91_prefix_negatives(found, text):
    assert found(text, ENTITY) == []


# --- near-misses -----------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "call 5876543210",  # mobile numbers start 6-9
        "call 987654321",  # 9 digits
        "call 98765432101",  # 11 digits, no trunk 0
        "call 98765 4321",  # 5-4 grouping
        "call +92 9876543210",  # other country code
        "call +1 9876543210",
        "call 9999999999",  # placeholder
        "call 98765_43210",
        "call A9876543210",  # glued to a letter
        "call 9876543210123",
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- hard negatives (engine level, with context rules) ----------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Order ID 9876543210 has shipped",
        "Invoice no. 8123456789 dated 12/03/2024",
        "txn ref 9123456789 failed, retry",
        "UTR 7123456789 for the NEFT",
        "PNR 8765432109 confirmed",
        "Rs 7000000000 market cap",
        "a/c no 9876543210 at SBI",  # account, not phone
        "Tracking AWB 9988776655",
        "OTP is 482913, valid for 10 minutes",
        "Meeting on 15/08/2025 at 10:30",
        "Price ₹1,299.00 incl. GST",
        "Aadhaar 987654321098 is in the file",  # 12 digits: not a phone
        "roll number 9876543210",
    ],
)
def test_hard_negative(found, text):
    assert found(text, ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Order 4471 shipped; mobile 9876543210 for updates", ["9876543210"]),
        ("call me on 09876543210, order id 9123456789", ["09876543210"]),
        ("my account's linked mobile is 9876543210", ["9876543210"]),
        ("my account: 9876543210", []),  # nearest cue is 'account' -> BANK_ACCOUNT's job
        ("OTP sent to 98765 43210", ["98765 43210"]),
        ("order id 9876543210, but call +91 9123456789", ["+91 9123456789"]),
    ],
)
def test_nearest_cue_decides(found, text, expected):
    assert found(text, ENTITY) == expected


def test_plus91_kept_even_with_negative_cue(found):
    assert found("order contact +91 9876543210", ENTITY) == ["+91 9876543210"]
