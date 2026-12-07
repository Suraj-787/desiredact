"""UPI_ID recognizer: positives, near-misses, hard negatives (all synthetic)."""

import pytest

from desiredact.core.recognizers import UpiIdRecognizer
from desiredact.core.recognizers.upi import UPI_PSP_HANDLES

from .conftest import spans

ENTITY = "UPI_ID"


@pytest.fixture(scope="module")
def rec():
    return UpiIdRecognizer()


# --- positives ---------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("my upi is ritvik@okhdfcbank", "ritvik@okhdfcbank"),
        ("pay to 9876543210@ybl please", "9876543210@ybl"),
        ("UPI: priya.sharma@oksbi", "priya.sharma@oksbi"),
        ("send to a_k-99@paytm", "a_k-99@paytm"),
        ("RITVIK@OKAXIS is my gpay", "RITVIK@OKAXIS"),
        ("Transfer the amount to ankit@ibl.", "ankit@ibl"),  # sentence-final period
        ("bhai mera UPI hai neha@okicici, paise bhej de", "neha@okicici"),  # Hinglish
        ("(suresh.k@axl)", "suresh.k@axl"),
        ("vpa=ravi@upi", "ravi@upi"),
        ("Kavya ka id kavya.gowda@ptyes hai", "kavya.gowda@ptyes"),
        ("deepak@wahdfcbank\nthanks", "deepak@wahdfcbank"),
    ],
)
def test_positive(rec, text, expected):
    assert [s for s, _ in spans(rec, text, ENTITY)] == [expected]


def test_exact_span_and_score(rec):
    text = "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request"
    (r,) = rec.analyze(text, [ENTITY], nlp_artifacts=None)
    assert (r.start, r.end) == (32, 49)
    assert text[r.start : r.end] == "ritvik@okhdfcbank"
    assert r.score == pytest.approx(0.85)


def test_two_ids_in_one_message(rec):
    text = "split it: half to anil@ybl and half to meera@oksbi"
    assert [s for s, _ in spans(rec, text, ENTITY)] == ["anil@ybl", "meera@oksbi"]


@pytest.mark.parametrize("psp", UPI_PSP_HANDLES)
def test_every_known_psp_matches(rec, psp):
    assert [s for s, _ in spans(rec, f"pay test.user@{psp} now", ENTITY)] == [f"test.user@{psp}"]


# --- near-misses -------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "ritvik@okhdfc",  # truncated PSP, not in list
        "ritvik@ybl1",  # PSP followed by extra char
        "ritvik@okhdfcbankx",
        "ritvik @ybl",  # space between handle and @
        "my id is @ybl",  # no handle
        "ritvik@",  # no PSP
        "ritvik.@ybl",  # handle may not end with '.'
        "ritvik@@ybl",
        "ritvik@y bl",
    ],
)
def test_near_miss(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- hard negatives ----------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "mail me at ritvik@gmail.com",
        "write to support@paytm.com for refunds",  # PSP name but it's a domain
        "user@ybl.co.in",
        "info@sbi.co.in is the bank's email",
        "follow @paytm on twitter",
        "offers at https://paytm.com/offers",
        "contact ritvik.sharma@outlook.com or ritvik@company.co.in",
        "Order #ODR-2024-118 ships Monday",
    ],
)
def test_hard_negative(rec, text):
    assert spans(rec, text, ENTITY) == []


# --- engine-level: interaction with EMAIL_ADDRESS & context -----------------

def test_email_is_email_not_upi(found):
    text = "My email is ritvik@gmail.com"
    assert found(text, "EMAIL_ADDRESS") == ["ritvik@gmail.com"]
    assert found(text, ENTITY) == []


def test_upi_is_upi_not_email(found):
    text = "My UPI is ritvik@okhdfcbank"
    assert found(text, ENTITY) == ["ritvik@okhdfcbank"]
    assert found(text, "EMAIL_ADDRESS") == []


def test_mixed_email_and_upi(found):
    text = "Email support@paytm.com, but pay ravi@paytm directly"
    assert found(text, ENTITY) == ["ravi@paytm"]
    assert found(text, "EMAIL_ADDRESS") == ["support@paytm.com"]


def test_context_boosts_score(analyzer):
    plain = analyzer.analyze("ok ravi@ybl", language="en", entities=[ENTITY])
    boosted = analyzer.analyze("UPI ravi@ybl", language="en", entities=[ENTITY])
    assert plain[0].score == pytest.approx(0.85)
    assert boosted[0].score > plain[0].score
