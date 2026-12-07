"""PIN_CODE recognizer: 6 digits, address context only (all synthetic)."""

import pytest

from desiredact.core.recognizers import PinCodeRecognizer

from .conftest import spans

ENTITY = "PIN_CODE"


@pytest.fixture(scope="module")
def rec():
    return PinCodeRecognizer()


# --- positives -----------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("Pincode: 560034", "560034"),
        ("PIN code 110001", "110001"),
        ("pin-code 400076", "400076"),
        ("12 MG Road, Koramangala, Bengaluru 560034", "560034"),
        ("Flat 4B, Sector 21, Noida, Uttar Pradesh - 201301", "201301"),
        ("Jaipur-302017", "302017"),
        ("Address: 5th Cross, Rajajinagar 560 010", "560 010"),  # spaced
        ("near Durga temple, Bhadravathi 577301", "577301"),  # unknown town, "near"
        ("Sitapur 261001", "261001"),  # place suffix -pur
        ("Deliver to 22 Gandhi Nagar, PIN 600020.", "600020"),
        ("Mysuru, Karnataka 570001", "570001"),
        ("ghar ka address Lucknow 226010 hai", "226010"),  # Hinglish
        ("560034 is our office pincode", "560034"),  # cue after
        ("Army post office, PIN 900123", "900123"),  # zone 9 = Army Postal Service
    ],
)
def test_positive(rec, text, expected):
    assert [s for s, _ in spans(rec, text, ENTITY)] == [expected]


def test_engine_detects_with_context(found):
    assert found("Ship to 14 Park Street, Kolkata 700016", ENTITY) == ["700016"]


# --- near-misses -----------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Pincode 060034",  # leading 0
        "Pincode 56003",  # 5 digits
        "Pincode 5600345",  # 7 digits
        "Pincode 560-034",
        "Pincode 560034.50",
        "Pincode A560034",
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- hard negatives -----------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Your OTP is 560034",
        "OTP for Bengaluru login: 482913",
        "UPI PIN 560034 do not share",
        "ATM pin 482913",
        "Order 560034 shipped to Mumbai",
        "Rs 250000 paid in Delhi",
        "Verification code 772211",
        "Flight to Chennai, PNR 560034",
        "Invoice 560034 for the Pune office",
        "Salary credited 560034",
        "Meeting at 10:30 on 15/08/2025",
        "560034",  # no context at all
        "Employee id 560034 in Bengaluru",
    ],
)
def test_hard_negative(found, text):
    assert found(text, ENTITY) == []
