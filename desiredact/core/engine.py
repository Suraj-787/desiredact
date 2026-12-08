"""Build the Presidio AnalyzerEngine used by DesiRedact.

The registry holds:

* Presidio's English recognizers that produce an entity on the allow-list: EMAIL_ADDRESS,
  IP_ADDRESS, and CREDIT_CARD as a subclass that also wants card grouping or a card cue (D8).
  The rest (US_*, UK_NHS, IBAN, URL, DATE_TIME, generic PHONE_NUMBER, ...) are not loaded;
* Presidio's Indian recognizers, which ship **disabled** (``enabled: false`` in
  presidio_analyzer/conf/default_recognizers.yaml) and are enabled here explicitly, unchanged,
  except IN_VEHICLE_REGISTRATION: Presidio's matches only compact plates and keeps unknown state
  codes, so ours (``recognizers/vehicle.py``) replaces it (docs/decisions.md, D5), and
  IN_GSTIN, which runs as a subclass that also checks the check character (D7), and
  IN_AADHAAR, a subclass that drops numbers whose nearest cue is UTR / ref / order ... (D9);
* spaCy NER restricted to PERSON, with a Hinglish-aware clean-up (``IndianAwareSpacyRecognizer``);
* our recognizers: UPI_ID, IFSC, IN_PHONE, BANK_ACCOUNT, IN_DL, PIN_CODE, Indian PERSON names,
  IN_VEHICLE_REGISTRATION, cue-gated IN_PASSPORT numbers that Presidio's pattern rejects, and
  old state-format IN_VOTER numbers (KA/04/032/123456).

``analyze`` only ever returns entities from ``REDACT_ENTITIES`` and resolves overlapping spans
with ``ENTITY_PRIORITY`` (see ``resolve_overlaps``).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Dict, Iterable, List, Optional

from presidio_analyzer import AnalyzerEngine, RecognizerRegistry, RecognizerResult
from presidio_analyzer.context_aware_enhancers import LemmaContextAwareEnhancer
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import (
    InPanRecognizer,
    InPassportRecognizer,
    InVoterRecognizer,
)

from .recognizers import (
    BankAccountRecognizer,
    GuardedCreditCardRecognizer,
    IfscRecognizer,
    InAadhaarCueGuardRecognizer,
    InDrivingLicenceRecognizer,
    InGstinChecksumRecognizer,
    IndianAwareSpacyRecognizer,
    IndianNameRecognizer,
    InPassportCueRecognizer,
    InPhoneRecognizer,
    InVehicleRegistrationRecognizer,
    InVoterOldFormatRecognizer,
    PinCodeRecognizer,
    UpiIdRecognizer,
)

logger = logging.getLogger(__name__)


def _drop_below_warning(record: logging.LogRecord) -> bool:
    return record.levelno >= logging.WARNING


# Presidio's DEBUG/INFO records include the analysed text (e.g. the context enhancer logs
# "Context list is: <tokens around the match>", raw values included). A filter, unlike a level,
# still holds when an application turns on DEBUG logging for everything.
for _name in ("presidio-analyzer", "decision_process"):
    logging.getLogger(_name).addFilter(_drop_below_warning)

SPACY_MODEL = "en_core_web_lg"
DEFAULT_SCORE_THRESHOLD = 0.5
# Presidio's default is 0.35; see docs/decisions.md (D1) for why we use 0.4.
CONTEXT_BOOST = 0.4
LANGUAGE = "en"

INDIAN_BUILTIN_RECOGNIZERS = (
    InPanRecognizer,
    InVoterRecognizer,
    InPassportRecognizer,
)
INDIAN_BUILTIN_ENTITIES = (
    "IN_AADHAAR",
    "IN_PAN",
    "IN_VEHICLE_REGISTRATION",
    "IN_VOTER",
    "IN_PASSPORT",
    "IN_GSTIN",
)
CUSTOM_ENTITIES = ("UPI_ID", "IFSC", "IN_PHONE", "BANK_ACCOUNT", "IN_DL", "PIN_CODE")
GENERIC_ENTITIES = ("EMAIL_ADDRESS", "PERSON", "CREDIT_CARD", "IP_ADDRESS")

# Everything DesiRedact will ever redact. Deliberately excluded: ORGANIZATION, LOCATION,
# DATE_TIME, NRP (city names, dates and companies are what make a prompt useful and are not
# personal on their own), URL, and the other countries' IDs (US_SSN, UK_NHS, ...), whose
# patterns mostly fire on Indian numbers by accident.
REDACT_ENTITIES = CUSTOM_ENTITIES + INDIAN_BUILTIN_ENTITIES + GENERIC_ENTITIES

# Overlap priority, most specific first. When two detected spans overlap, the one whose
# entity comes first here is kept and the other is dropped:
#
#  1. UPI_ID         handle@psp; the handle is often a phone number or a name
#                    (9876543210@ybl is a UPI id, not a phone; ritvik@oksbi not a PERSON)
#  2. EMAIL_ADDRESS  the local part may look like a name or a phone number
#  3. IN_GSTIN       15 chars that embed a PAN (29ABCPK1234F1Z5 contains ABCPK1234F)
#  4. IN_AADHAAR     Verhoeff-checksummed 12 digits; beats BANK_ACCOUNT / IN_PHONE / PIN
#  5. CREDIT_CARD    Luhn-checked 13-19 digits; beats BANK_ACCOUNT
#  6. IFSC           fixed 11-char shape with a bank-code list
#  7. IN_DL          15 chars; its start looks like a vehicle registration (KA01...)
#  8. IN_VEHICLE_REGISTRATION
#  9. IN_PAN
# 10. IN_PASSPORT
# 11. IN_VOTER
# 12. IP_ADDRESS
# 13. IN_PHONE       fixed shape (10 digits starting 6-9) beats the generic one below
# 14. BANK_ACCOUNT   any 9-18 digits next to an account cue: the least specific numeric shape
# 15. PIN_CODE       6 digits
# 16. PERSON         NER / gazetteer: least precise, always yields to a structured identifier
#
# Same-type overlaps (spaCy "Ritvik" + gazetteer "Ritvik Sharma") are merged into one span
# first; across types, ties in priority cannot happen, so the order above fully decides.
ENTITY_PRIORITY = (
    "UPI_ID",
    "EMAIL_ADDRESS",
    "IN_GSTIN",
    "IN_AADHAAR",
    "CREDIT_CARD",
    "IFSC",
    "IN_DL",
    "IN_VEHICLE_REGISTRATION",
    "IN_PAN",
    "IN_PASSPORT",
    "IN_VOTER",
    "IP_ADDRESS",
    "IN_PHONE",
    "BANK_ACCOUNT",
    "PIN_CODE",
    "PERSON",
)
_RANK: Dict[str, int] = {e: i for i, e in enumerate(ENTITY_PRIORITY)}
assert set(ENTITY_PRIORITY) == set(REDACT_ENTITIES), "every redacted entity needs a priority"


def _nlp_engine():
    config = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": LANGUAGE, "model_name": SPACY_MODEL}],
    }
    return NlpEngineProvider(nlp_configuration=config).create_engine()


def build_registry(nlp_engine=None) -> RecognizerRegistry:
    registry = RecognizerRegistry(supported_languages=[LANGUAGE])
    registry.load_predefined_recognizers(languages=[LANGUAGE], nlp_engine=nlp_engine)
    allowed = set(REDACT_ENTITIES)
    replaced = {"SpacyRecognizer", "CreditCardRecognizer"}  # by our subclasses below
    for rec in list(registry.recognizers):
        if rec.name in replaced or not allowed & set(rec.supported_entities):
            registry.remove_recognizer(rec.name)
    for cls in INDIAN_BUILTIN_RECOGNIZERS:
        registry.add_recognizer(cls())
    for rec in (
        UpiIdRecognizer(),
        IfscRecognizer(),
        InPhoneRecognizer(),
        BankAccountRecognizer(),
        InDrivingLicenceRecognizer(),
        PinCodeRecognizer(),
        InVehicleRegistrationRecognizer(),
        InPassportCueRecognizer(),  # Presidio's stays; this adds the numbers it rejects (D6)
        InVoterOldFormatRecognizer(),  # Presidio's stays; this adds the pre-national format
        InGstinChecksumRecognizer(),  # Presidio's GSTIN + the check character (D7)
        GuardedCreditCardRecognizer(),  # Presidio's Luhn check + card shape or cue (D8)
        InAadhaarCueGuardRecognizer(),  # Presidio's Aadhaar minus UTR/ref/order numbers (D9)
        IndianNameRecognizer(),
        IndianAwareSpacyRecognizer(),
    ):
        registry.add_recognizer(rec)
    return registry


@lru_cache(maxsize=4)
def build_analyzer(
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    context_boost: float = CONTEXT_BOOST,
) -> AnalyzerEngine:
    """Create (once per threshold / boost) the DesiRedact analyzer."""
    nlp_engine = _nlp_engine()
    enhancer = LemmaContextAwareEnhancer(
        context_similarity_factor=context_boost,
        context_prefix_count=5,
        context_suffix_count=3,  # also catch "HDFC0001234 is my IFSC"
        context_matching_mode="whole_word",  # 'bank' must not fire on 'okhdfcbank'
    )
    return AnalyzerEngine(
        nlp_engine=nlp_engine,
        registry=build_registry(nlp_engine),
        context_aware_enhancer=enhancer,
        default_score_threshold=score_threshold,
        supported_languages=[LANGUAGE],
    )


def _overlaps(a: RecognizerResult, b: RecognizerResult) -> bool:
    return a.start < b.end and b.start < a.end


def _merge_same_type(results: List[RecognizerResult]) -> List[RecognizerResult]:
    """Union overlapping spans of the same entity type; keep the best score's metadata."""
    merged: List[RecognizerResult] = []
    for r in sorted(results, key=lambda r: (r.entity_type, r.start, -r.end)):
        last = merged[-1] if merged else None
        if last and last.entity_type == r.entity_type and r.start < last.end:
            if r.score > last.score:
                last.score = r.score
                last.analysis_explanation = r.analysis_explanation
                last.recognition_metadata = r.recognition_metadata
            last.end = max(last.end, r.end)
        else:
            merged.append(
                RecognizerResult(
                    r.entity_type, r.start, r.end, r.score,
                    analysis_explanation=r.analysis_explanation,
                    recognition_metadata=r.recognition_metadata,
                )
            )
    return merged


def resolve_overlaps(results: Iterable[RecognizerResult]) -> List[RecognizerResult]:
    """Return non-overlapping results, sorted by position.

    1. same-type overlaps are merged (union span, highest score);
    2. across types, spans are accepted greedily in ``ENTITY_PRIORITY`` order (then score,
       then length) and any span overlapping an accepted one is dropped.
    """
    candidates = _merge_same_type(list(results))
    candidates.sort(
        key=lambda r: (_RANK.get(r.entity_type, len(_RANK)), -r.score, -(r.end - r.start), r.start)
    )
    chosen: List[RecognizerResult] = []
    for r in candidates:
        if not any(_overlaps(r, c) for c in chosen):
            chosen.append(r)
        else:
            logger.debug("overlap: dropped %s at %d-%d", r.entity_type, r.start, r.end)
    return sorted(chosen, key=lambda r: r.start)


def analyze(
    text: str,
    entities: Optional[Iterable[str]] = None,
    score_threshold: Optional[float] = None,
    resolve: bool = True,
    context_boost: float = CONTEXT_BOOST,
) -> List[RecognizerResult]:
    """Detect allow-listed PII in ``text``; results sorted by position.

    ``entities`` narrows the search to a subset of ``REDACT_ENTITIES`` (others raise
    ``ValueError``). With ``resolve=False`` overlapping spans are returned as found.
    ``context_boost`` exists for the evaluation (0.35 vs 0.4, docs/decisions.md D1).
    """
    if entities is None:
        wanted = list(REDACT_ENTITIES)
    else:
        wanted = list(entities)
        unknown = sorted(set(wanted) - set(REDACT_ENTITIES))
        if unknown:
            raise ValueError(f"not on the REDACT_ENTITIES allow-list: {', '.join(unknown)}")
    results = build_analyzer(context_boost=context_boost).analyze(
        text=text,
        language=LANGUAGE,
        entities=wanted,
        score_threshold=score_threshold,
    )
    results = resolve_overlaps(results) if resolve else sorted(results, key=lambda r: (r.start, -r.score))
    for r in results:  # never log raw values: type + position + score only
        logger.debug("found %s at %d-%d score=%.2f", r.entity_type, r.start, r.end, r.score)
    return results
