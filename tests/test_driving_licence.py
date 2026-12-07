"""IN_DL recognizer: Sarathi-format driving licence numbers (all synthetic)."""

import datetime

import pytest

from desiredact.core.recognizers import InDrivingLicenceRecognizer

from .conftest import spans

ENTITY = "IN_DL"


@pytest.fixture(scope="module")
def rec():
    return InDrivingLicenceRecognizer()


@pytest.mark.parametrize(
    "text, expected",
    [
        ("KA0120150001234", "KA0120150001234"),
        ("DL no KA01 20150001234", "KA01 20150001234"),
        ("licence MH-12-2011-0012345", "MH-12-2011-0012345"),
        ("DL0420110012345", "DL0420110012345"),  # Delhi state code
        ("tn22 20190098765", "tn22 20190098765"),  # lower case
        ("my driving licence is UP14 19990012345.", "UP14 19990012345"),
    ],
)
def test_positive(rec, text, expected):
    results = spans(rec, text, ENTITY)
    assert [s for s, _ in results] == [expected]
    assert results[0][1] == pytest.approx(0.6)


@pytest.mark.parametrize(
    "text",
    [
        "XX0120150001234",  # unknown state code
        "QQ0120150001234",
        "KA0018500001234",  # year 1850
        f"KA01{datetime.date.today().year + 1}0001234",  # future year
        "KA0020150001234",  # RTO 00
        "KA0120150000000",  # serial all zeros
        "KA012015000123",  # 6-digit serial
        "KA01201500012345",  # 8-digit serial
        "KAA0120150001234",
        "KA0120150001234X",
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


def test_context_boosts(analyzer):
    plain = analyzer.analyze("ref KA0120150001234", language="en", entities=[ENTITY])
    boosted = analyzer.analyze("DL number KA0120150001234", language="en", entities=[ENTITY])
    assert plain[0].score == pytest.approx(0.6)
    assert boosted[0].score > plain[0].score


def test_dl_beats_vehicle_registration(detect):
    text = "My DL is KA01 20150001234"
    assert detect(text) == [("IN_DL", "KA01 20150001234")]


@pytest.mark.parametrize(
    "text",
    [
        "Order 2015000123456 shipped",
        "Invoice INV-2024-0001234 dated 12/03/2024",
        "Vehicle KA01AB1234 parked",  # a plate, not a DL
        "GSTIN 29ABCPK1234F1Z5",
        "Price Rs 20,150 for 2015 model",
    ],
)
def test_hard_negative(found, text):
    assert found(text, ENTITY) == []
