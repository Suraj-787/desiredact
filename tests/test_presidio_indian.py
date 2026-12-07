"""Presidio's shipped Indian recognizers: verify they are enabled and behave as expected.

We do not modify these recognizers; these tests pin their observed behaviour in our engine.
"""

import random

import pytest
from presidio_analyzer import RecognizerRegistry

from desiredact.core import INDIAN_BUILTIN_ENTITIES
from desiredact.core.engine import INDIAN_BUILTIN_RECOGNIZERS, build_registry
from desiredact.core.verhoeff import is_valid, make_invalid, make_valid

_rng = random.Random(1234)


def _synthetic_aadhaar_prefix() -> str:
    # first digit 2-9 (Presidio rejects 0/1), rest random
    return str(_rng.randint(2, 9)) + "".join(str(_rng.randint(0, 9)) for _ in range(10))


VALID_AADHAAR = [make_valid(_synthetic_aadhaar_prefix()) for _ in range(5)]
INVALID_AADHAAR = [make_invalid(_synthetic_aadhaar_prefix()) for _ in range(5)]


# --- registry ---------------------------------------------------------------

def test_vanilla_registry_has_no_indian_recognizers():
    """Observed in presidio-analyzer 2.2.366: all six ship with `enabled: false`."""
    vanilla = RecognizerRegistry()
    vanilla.load_predefined_recognizers(languages=["en"])
    names = {r.name for r in vanilla.recognizers}
    for cls in INDIAN_BUILTIN_RECOGNIZERS:
        assert cls.__name__ not in names


def test_our_registry_enables_all_indian_recognizers_once():
    registry = build_registry()
    names = [r.name for r in registry.recognizers]
    for cls in INDIAN_BUILTIN_RECOGNIZERS:
        assert names.count(cls.__name__) == 1
    entities = set(registry.get_supported_entities(languages=["en"]))
    assert set(INDIAN_BUILTIN_ENTITIES) <= entities
    assert {"UPI_ID", "IFSC"} <= entities


# --- Verhoeff helper ----------------------------------------------------------

@pytest.mark.parametrize("number", VALID_AADHAAR)
def test_verhoeff_valid(number):
    assert len(number) == 12 and is_valid(number)


@pytest.mark.parametrize("number", INVALID_AADHAAR)
def test_verhoeff_invalid(number):
    assert len(number) == 12 and not is_valid(number)


# --- IN_AADHAAR (checksum-validated) -------------------------------------------

@pytest.mark.parametrize("number", VALID_AADHAAR)
def test_aadhaar_valid_checksum_detected(found, number):
    assert found(f"My aadhaar is {number}", "IN_AADHAAR") == [number]
    spaced = f"{number[:4]} {number[4:8]} {number[8:]}"
    assert found(f"Aadhaar: {spaced}", "IN_AADHAAR") == [spaced]


@pytest.mark.parametrize("number", INVALID_AADHAAR)
def test_aadhaar_bad_checksum_rejected(found, number):
    assert found(f"My aadhaar is {number}", "IN_AADHAAR") == []


def test_aadhaar_rejects_leading_one(found):
    assert found(f"aadhaar {make_valid('12345678901')}", "IN_AADHAAR") == []


# --- IN_PAN ---------------------------------------------------------------------

def test_pan_detected(found):
    assert found("My PAN is ABCPK1234F", "IN_PAN") == ["ABCPK1234F"]


def test_pan_wrong_shape_rejected(found):
    assert found("My PAN is ABCP1234F", "IN_PAN") == []  # 9 chars


def test_pan_weak_pattern_needs_context(found):
    # 4th letter 'E' is not a valid PAN holder type -> medium pattern (0.1), needs context
    assert found("PAN: ABCDE1234F", "IN_PAN") == ["ABCDE1234F"]
    assert found("Coupon ABCDE1234F applied", "IN_PAN") == []


# --- IN_VEHICLE_REGISTRATION ----------------------------------------------------

@pytest.mark.parametrize("plate", ["KA01AB1234", "MH12DE1433", "DL3CAB1234"])
def test_vehicle_detected(found, plate):
    assert found(f"My car number is {plate}", "IN_VEHICLE_REGISTRATION") == [plate]


def test_vehicle_valid_state_gets_full_score(analyzer):
    (r,) = analyzer.analyze("Order KA01AB1234", language="en", entities=["IN_VEHICLE_REGISTRATION"])
    assert r.score == pytest.approx(1.0)


def test_vehicle_unknown_state_not_rejected(analyzer):
    """Observed: for an unknown state code the validator returns None (not False), so the
    base pattern score 0.5 is kept and the match passes our 0.5 threshold. Pinned here;
    a candidate improvement for step 6 (e.g. wrap and drop non-validated plates)."""
    (r,) = analyzer.analyze(
        "My car number is QQ01AB1234", language="en", entities=["IN_VEHICLE_REGISTRATION"]
    )
    assert r.score == pytest.approx(0.5)


# --- IN_VOTER -------------------------------------------------------------------

def test_voter_with_context(found):
    assert found("My voter id is ABC1234567", "IN_VOTER") == ["ABC1234567"]


def test_voter_without_context_rejected(found):
    assert found("Order ABC1234567 shipped", "IN_VOTER") == []


# --- IN_PASSPORT ----------------------------------------------------------------

def test_passport_with_context(found):
    assert found("My passport number is J8369854", "IN_PASSPORT") == ["J8369854"]


def test_passport_without_context_rejected(found):
    assert found("Code J8369854 applied", "IN_PASSPORT") == []


# --- IN_GSTIN -------------------------------------------------------------------

def test_gstin_detected(found):
    assert found("Our GSTIN is 29ABCPK1234F1Z5", "IN_GSTIN") == ["29ABCPK1234F1Z5"]


@pytest.mark.parametrize(
    "bad",
    [
        "29ABCPK1234F1X5",  # 14th char must be Z
        "99ABCPK1234F1Z5",  # state code > 37
        "29AB1231234F1Z5",  # embedded PAN part malformed
    ],
)
def test_gstin_malformed_rejected(found, bad):
    assert found(f"GSTIN {bad}", "IN_GSTIN") == []


def test_gstin_checksum_not_verified(found):
    """Observed: Presidio validates GSTIN structure but NOT the 15th check character.
    Pinned so we notice if upstream changes; a candidate improvement for step 6."""
    assert found("GSTIN 29ABCPK1234F1Z9", "IN_GSTIN") == ["29ABCPK1234F1Z9"]
