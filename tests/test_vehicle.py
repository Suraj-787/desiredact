"""IN_VEHICLE_REGISTRATION: our recognizer, which replaces Presidio's (all plates synthetic)."""

import pytest

from desiredact.core.recognizers import InVehicleRegistrationRecognizer

from .conftest import spans

ENTITY = "IN_VEHICLE_REGISTRATION"


@pytest.fixture(scope="module")
def rec():
    return InVehicleRegistrationRecognizer()


# --- positives: every written form of a plate -------------------------------------

@pytest.mark.parametrize(
    "plate, score",
    [
        ("KA 01 AB 1234", 0.85),  # spaced
        ("KA-01-AB-1234", 0.85),  # dashed
        ("RJ.14.CD.5678", 0.85),  # dotted
        ("KA01 AB 1234", 0.85),  # mixed
        ("KA01AB1234", 0.7),  # compact
        ("MH 12 A 4321", 0.85),  # one-letter series
        ("MH12A4321", 0.7),
        ("TN 09 BXC 4455", 0.85),  # three-letter series
        ("DL 3C AB 1234", 0.85),  # Delhi: 1-digit RTO + category letter
        ("DL3CAB1234", 0.7),
        ("DL 10 CA 1234", 0.85),
        ("DL 8S A 7788", 0.85),
        ("22 BH 1234 AA", 0.85),  # Bharat series
        ("23BH4567KL", 0.85),
        ("24-BH-0099-C", 0.85),
        ("ka01ab1234", 0.3),  # lower case: needs context
        ("MH 12 AB 123", 0.3),  # short serial: needs context
    ],
)
def test_plate_forms(rec, plate, score):
    assert spans(rec, f"plate {plate} here", ENTITY) == [(plate, pytest.approx(score))]


@pytest.mark.parametrize(
    "text, plate",
    [
        ("My bike KA 01 AB 1234 got towed", "KA 01 AB 1234"),
        ("meri gaadi MP 10 U 3087 ka challan kitna hai", "MP 10 U 3087"),
        ("parking slip pe gadi no DL 3C AB 1234 likh do", "DL 3C AB 1234"),
        ("my car ka01ab1234 was towed", "ka01ab1234"),  # lower case + context
        ("car MH 12 AB 123 outside", "MH 12 AB 123"),  # short serial + context
        ("number 22 BH 1234 AA hai", "22 BH 1234 AA"),
    ],
)
def test_engine_detects(found, text, plate):
    assert found(text, ENTITY) == [plate]


# --- near-misses and hard negatives ------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "plate QQ 01 AB 1234",  # not a state code
        "plate KA 00 AB 1234",  # RTO 00
        "plate KA 01 AB 0000",  # zero serial
        "plate KA 01 ABCD 1234",  # 4-letter series outside Delhi
        "plate 20 BH 1234 AA",  # BH series started in 2021
        "plate XKA01AB1234",  # glued to a letter
        "plate KA01AB12345",  # too many digits
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


@pytest.mark.parametrize(
    "text",
    [
        "ka01ab1234",  # lower case, no context
        "MH 12 AB 123",  # short serial, no context
        "My DL is KA01 20150001234",  # a driving licence
        "GSTIN 29ABCPK1234F1Z5",
        "PAN ABCPK1234F",
        "IFSC HDFC0001234",
        "My voter id is ABC1234567",
        "Order OD1234AB5678 shipped",
        "Flight UK 812 to Delhi",
        "Invoice INV-2024-0001234",
    ],
)
def test_hard_negative(found, text):
    assert found(text, ENTITY) == []
