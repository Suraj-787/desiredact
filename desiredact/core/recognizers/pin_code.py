"""Indian postal PIN code recognizer (PIN_CODE).

A PIN is 6 digits, first digit 1-9 (postal zone; 9 = Army Postal Service), sometimes written
``560 034``. Six-digit numbers are everywhere (OTPs, amounts, order ids), so a PIN is only
reported when an *address* cue is nearest to it: ``pincode``, ``pin code``, ``address``,
``road``, ``layout``, or -- right before/after the number -- a known city/state or a token
with an Indian place-name ending (``-nagar``, ``-pur``, ``-abad``, ``-halli``, ``-uru`` ...).
Negative cues (``otp``, ``upi pin``, ``atm pin``, ``Rs``, ``order`` ...) win when closer.
"""

from __future__ import annotations

from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer, RecognizerResult

from ._context import ContextCues
from .lexicons import looks_like_place

PIN_REGEX = r"(?<![\w.,₹/])[1-9]\d{5}(?![\w]|[.,/:]\d)"
PIN_SPACED_REGEX = r"(?<![\w.,₹/])[1-9]\d{2} \d{3}(?![\w]|[ .,/:]\d)"

PIN_CUES = ContextCues(
    positive=[
        "address", "addr", "pincode", "pin code", "pin", "postal code", "postal", "zip",
        "zipcode", "zip code", "post office", "po", "post", "district", "dist", "taluk",
        "taluka", "tehsil", "village", "town", "city", "state", "nagar", "layout", "road",
        "rd", "street", "colony", "sector", "block", "phase", "stage", "cross", "main", "flat",
        "house", "apartment", "apartments", "apt", "floor", "building", "bldg", "society",
        "near", "opp", "opposite", "landmark", "deliver", "delivery", "ship", "shipping",
        "courier", "residence", "resident", "permanent address", "current address",
    ],
    negative=[
        "otp", "code", "verification code", "mpin", "upi pin", "atm pin", "card pin",
        "pin number", "password", "pwd", "passcode", "cvv", "order", "invoice", "inv", "bill",
        "txn", "transaction", "ref", "utr", "pnr", "booking", "ticket", "tracking", "awb",
        "flight", "train", "rs", "inr", "₹", "amount", "amt", "price", "total", "salary",
        "balance", "emi", "account", "a/c", "acc", "phone", "mobile", "roll", "registration",
        "application", "serial", "model", "employee", "emp", "id", "login", "log in",
        "sign in", "valid", "expires",
    ],
    before=8,
    after=4,
    positive_token=looks_like_place,
    positive_token_reach=2,
)


class PinCodeRecognizer(PatternRecognizer):
    """6-digit Indian PIN codes, reported only in an address context."""

    PATTERNS = [
        Pattern("PIN_CODE", PIN_REGEX, 0.6),
        Pattern("PIN_CODE (spaced)", PIN_SPACED_REGEX, 0.6),
    ]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "PIN_CODE",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or PIN_CUES.single_words(),
            supported_language=supported_language,
            name=name or "PinCodeRecognizer",
        )

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        return [r for r in results if PIN_CUES.nearest(text, r.start, r.end) is True]
