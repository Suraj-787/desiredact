"""IN_AADHAAR: a Verhoeff-valid 12-digit number whose nearest cue is a transaction cue
(UTR, ref, txn, transaction id, order, invoice, PNR) is not an Aadhaar number (D9).

All numbers are synthetic, generated with a valid Verhoeff check digit.
"""

import random

import pytest

from desiredact.core.engine import build_registry
from desiredact.core.verhoeff import make_valid

ENTITY = "IN_AADHAAR"

_rng = random.Random(90210)


def _valid() -> str:
    return make_valid(str(_rng.randint(2, 9)) + "".join(str(_rng.randint(0, 9)) for _ in range(10)))


def _spaced(n: str) -> str:
    return f"{n[:4]} {n[4:8]} {n[8:]}"


N1, N2, N3, N4 = _valid(), _valid(), _valid(), _valid()


@pytest.mark.parametrize(
    "text, expected",
    [
        (f"Bhaiya mera aadhar {N1} hai, KYC pending dikha raha", N1),
        (f"Please update UID {_spaced(N2)} in the hostel form", _spaced(N2)),
        # an Aadhaar cue nearer than a transaction cue wins
        (f"order cancel karne ke liye aadhaar {N3} maanga", N3),
        (f"For the invoice they want my Aadhaar number: {_spaced(N4)}", _spaced(N4)),
        # no cue at all: Presidio's behaviour is unchanged
        (f"{N1} please verify kar do", N1),
        # a transaction cue in the next clause belongs to something else
        (f"{_spaced(N2)} is linked, order still not shipped", _spaced(N2)),
    ],
)
def test_aadhaar_kept(found, text, expected):
    assert found(text, ENTITY) == [expected]


@pytest.mark.parametrize(
    "text",
    [
        f"Paisa kat gaya but UTR {N1} dikha raha hai, refund kab aayega?",
        f"NEFT done, UTR no. {_spaced(N2)}",
        f"Bank ne ref {N3} diya hai complaint ke liye",
        f"Ref: {_spaced(N4)} - please check the status",
        f"txn {N1} failed twice yesterday",
        f"Transaction ID {N2} shows pending in the app",
        f"My order {_spaced(N3)} hasn't been delivered yet",
        f"invoice {N4} mein GST galat lagaya hai",
        f"PNR {N1} ka chart abhi tak nahi bana",
        f"{N2} is the UTR for my rent payment",  # cue after the number, same clause
        f"Please share {_spaced(N3)} invoice copy",
    ],
)
def test_transaction_cue_is_not_aadhaar(detect, text):
    # nothing else (phone, bank account, card) picks the number up either
    assert detect(text) == []


def test_presidio_aadhaar_replaced_by_guarded_subclass():
    names = [rec.name for rec in build_registry().recognizers]
    assert "InAadhaarRecognizer" not in names
    assert names.count("InAadhaarCueGuardRecognizer") == 1
