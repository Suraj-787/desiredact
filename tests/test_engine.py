"""Engine: REDACT_ENTITIES allow-list, overlap resolution, context-cue helper."""

import random

import pytest
from presidio_analyzer import RecognizerResult

from desiredact.core import ENTITY_PRIORITY, REDACT_ENTITIES, analyze, resolve_overlaps
from desiredact.core.engine import build_registry
from desiredact.core.recognizers._context import ContextCues
from desiredact.core.verhoeff import make_valid

_rng = random.Random(42)


def _aadhaar() -> str:
    return make_valid(str(_rng.randint(2, 9)) + "".join(str(_rng.randint(0, 9)) for _ in range(10)))


# --- allow-list ----------------------------------------------------------------------

def test_allow_list_contents():
    assert set(REDACT_ENTITIES) == {
        "UPI_ID", "IFSC", "IN_PHONE", "BANK_ACCOUNT", "IN_DL", "PIN_CODE",
        "IN_AADHAAR", "IN_PAN", "IN_VEHICLE_REGISTRATION", "IN_VOTER", "IN_PASSPORT", "IN_GSTIN",
        "EMAIL_ADDRESS", "PERSON", "CREDIT_CARD", "IP_ADDRESS",
    }
    for excluded in ("ORGANIZATION", "DATE_TIME", "LOCATION", "NRP", "PHONE_NUMBER", "URL",
                     "US_SSN", "US_BANK_NUMBER", "US_DRIVER_LICENSE", "UK_NHS", "IBAN_CODE"):
        assert excluded not in REDACT_ENTITIES


def test_registry_only_loads_allowed_recognizers():
    registry = build_registry()
    for rec in registry.recognizers:
        assert set(rec.supported_entities) <= set(REDACT_ENTITIES), rec.name
    names = {r.name for r in registry.recognizers}
    assert "SpacyRecognizer" not in names and "IndianAwareSpacyRecognizer" in names
    assert not {"UsSsnRecognizer", "NhsRecognizer", "DateRecognizer", "PhoneRecognizer"} & names


def test_no_foreign_id_recognizer_is_loaded():
    from presidio_analyzer import RecognizerRegistry

    vanilla = RecognizerRegistry()
    vanilla.load_predefined_recognizers(languages=["en"])
    foreign = {
        r.name for r in vanilla.recognizers
        if any(e.split("_")[0] in {"US", "UK", "AU", "SG", "ES", "IT", "PL", "FI", "KR", "TH"}
               or e in {"IBAN_CODE", "MEDICAL_LICENSE", "NRP", "CRYPTO", "PHONE_NUMBER"}
               for e in r.supported_entities)
    }
    assert foreign  # the vanilla registry does ship them
    assert not foreign & {r.name for r in build_registry().recognizers}


def test_foreign_id_shapes_get_no_foreign_label():
    text = (
        "SSN 123-45-6789, ITIN 912-34-5678, US passport 912803456, routing 021000021, "
        "IBAN GB82WEST12345698765432, driver license D1234567, ABN 51 824 753 556"
    )
    assert analyze(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Booked a flight from Delhi to Chennai on 5th Jan 2025 for Rs 4,500, landing at 10:30 am.",
        "Diwali sale in Mumbai and Pune: 40% off, ₹1,299 only till 31/10/2024!",
        "Order #4471 from Flipkart reaches Bengaluru by Monday, 12 March; total INR 2,499.00",
        "Infosys and TCS opened new offices in Hyderabad and Kochi last year.",
        "Kal Jaipur jaana hai, train 6:45 pm ki hai, ticket 850 rupees ka.",
        "The meeting with the Karnataka team is on 2025-01-15 at 3 pm IST.",
        "Invoice INV-2024-000123 dated 12/03/2024 for Rs 45,000 incl. 18% GST",
        "OTP is 482913, valid for 10 minutes. Do not share it.",
    ],
)
def test_normal_indian_message_has_no_redactions(text):
    assert analyze(text) == []


def test_excluded_entity_rejected():
    with pytest.raises(ValueError, match="DATE_TIME"):
        analyze("on 12 March", entities=["DATE_TIME"])


def test_entity_subset():
    text = "PAN ABCPK1234F, UPI ritvik@okhdfcbank"
    assert [r.entity_type for r in analyze(text, entities=["UPI_ID"])] == ["UPI_ID"]


# --- context boost (docs/decisions.md D1) ----------------------------------------------------

def test_context_boost_decides_weak_builtin_patterns():
    # PAN whose 4th letter is not a holder type: Presidio's medium pattern, base 0.1
    text = "PAN: ABCDE1234F"
    assert [r.entity_type for r in analyze(text, context_boost=0.4)] == ["IN_PAN"]
    assert analyze(text, context_boost=0.35) == []  # 0.1 + 0.35 = 0.45 < 0.5


def test_passport_no_longer_depends_on_boost():
    # D6: the cue-gated passport recognizer (0.6) passes with either boost
    text = "My passport number is J8369854"
    for boost in (0.35, 0.4):
        assert [r.entity_type for r in analyze(text, context_boost=boost)] == ["IN_PASSPORT"]


def test_context_boost_does_not_change_our_recognizers():
    text = "Hi Kiran, a/c no 50100234567890, landline 080-23456789, Bengaluru 560001"
    def kinds(boost):
        return [(r.entity_type, r.start) for r in analyze(text, context_boost=boost)]
    assert kinds(0.35) == kinds(0.4)
    assert len(kinds(0.4)) == 4


# --- overlap resolution (unit) --------------------------------------------------------------

def _r(entity, start, end, score=0.85):
    return RecognizerResult(entity, start, end, score)


def test_priority_covers_allow_list():
    assert set(ENTITY_PRIORITY) == set(REDACT_ENTITIES)
    assert len(ENTITY_PRIORITY) == len(set(ENTITY_PRIORITY))


@pytest.mark.parametrize(
    "winner, loser",
    [
        ("UPI_ID", "IN_PHONE"),
        ("UPI_ID", "PERSON"),
        ("EMAIL_ADDRESS", "PERSON"),
        ("IN_GSTIN", "IN_PAN"),
        ("IN_AADHAAR", "BANK_ACCOUNT"),
        ("IN_AADHAAR", "IN_PHONE"),
        ("CREDIT_CARD", "BANK_ACCOUNT"),
        ("IN_DL", "IN_VEHICLE_REGISTRATION"),
        ("IN_PHONE", "BANK_ACCOUNT"),
        ("BANK_ACCOUNT", "PIN_CODE"),
        ("IFSC", "PERSON"),
    ],
)
def test_more_specific_entity_wins(winner, loser):
    # the loser has the higher score and the longer span: priority still decides
    results = [_r(loser, 0, 20, 1.0), _r(winner, 5, 15, 0.6)]
    (kept,) = resolve_overlaps(results)
    assert kept.entity_type == winner
    (kept,) = resolve_overlaps(list(reversed(results)))
    assert kept.entity_type == winner


def test_same_type_overlaps_are_merged():
    kept = resolve_overlaps([_r("PERSON", 0, 6, 0.85), _r("PERSON", 0, 13, 0.6)])
    assert [(k.start, k.end, k.score) for k in kept] == [(0, 13, 0.85)]


def test_non_overlapping_results_untouched():
    kept = resolve_overlaps([_r("PERSON", 20, 26), _r("IN_PHONE", 0, 10), _r("IN_PAN", 10, 20)])
    assert [(k.entity_type, k.start) for k in kept] == [("IN_PHONE", 0), ("IN_PAN", 10), ("PERSON", 20)]


def test_loser_dropped_even_if_it_overlaps_only_partly():
    kept = resolve_overlaps([_r("UPI_ID", 10, 25), _r("PERSON", 0, 15)])
    assert [k.entity_type for k in kept] == ["UPI_ID"]


# --- overlap resolution (end-to-end) ---------------------------------------------------------

def test_upi_beats_phone_end_to_end():
    text = "pay 9876543210@ybl now"
    raw = {r.entity_type for r in analyze(text, resolve=False)}
    assert {"UPI_ID", "IN_PHONE"} <= raw  # both fire...
    assert [(r.entity_type, text[r.start : r.end]) for r in analyze(text)] == [
        ("UPI_ID", "9876543210@ybl")
    ]  # ...one survives


def test_aadhaar_beats_bank_account_end_to_end():
    number = _aadhaar()
    text = f"credit it to account {number}"  # user pasted an Aadhaar where an a/c goes
    raw = {r.entity_type for r in analyze(text, resolve=False)}
    assert {"IN_AADHAAR", "BANK_ACCOUNT"} <= raw
    assert [r.entity_type for r in analyze(text)] == ["IN_AADHAAR"]


def test_upi_handle_name_not_person(detect):
    assert detect("send it to ritvik.sharma@oksbi") == [("UPI_ID", "ritvik.sharma@oksbi")]


def test_gstin_beats_pan(detect):
    assert detect("Our GSTIN is 29ABCPK1234F1Z5") == [("IN_GSTIN", "29ABCPK1234F1Z5")]


def test_full_message(detect):
    text = (
        "Hi, I am Ritvik Sharma. My PAN is ABCPK1234F, UPI ritvik@okhdfcbank, "
        "mobile +91 98765 43210, a/c no 50100234567890 (IFSC HDFC0001234). "
        "Address: 12 MG Road, Bengaluru 560001. Order #4471 placed on 12/03/2024 for Rs 1,299."
    )
    assert detect(text) == [
        ("PERSON", "Ritvik Sharma"),
        ("IN_PAN", "ABCPK1234F"),
        ("UPI_ID", "ritvik@okhdfcbank"),
        ("IN_PHONE", "+91 98765 43210"),
        ("BANK_ACCOUNT", "50100234567890"),
        ("IFSC", "HDFC0001234"),
        ("PIN_CODE", "560001"),
    ]


# --- ContextCues ------------------------------------------------------------------------------

CUES = ContextCues(positive=["pin", "pin code", "address"], negative=["otp", "upi pin"], before=4, after=3)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("pin code 560034", True),
        ("UPI pin 560034", False),  # longest cue wins
        ("address ... OTP 560034", False),  # nearest cue wins
        ("OTP ... address 560034", True),
        ("560034 is the pin", True),  # cue after
        ("560034, OTP later", None),  # after-scan stops at the clause boundary
        ("the value 560034", None),
        ("address one two three four five 560034", None),  # outside the window
    ],
)
def test_context_cues(text, expected):
    start = text.index("560034")
    assert CUES.nearest(text, start, start + 6) is expected
