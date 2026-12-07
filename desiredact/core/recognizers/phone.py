"""Indian phone number recognizer (IN_PHONE).

Mobile numbers are 10 digits starting 6-9 (TRAI numbering plan), written with an optional
country / trunk prefix and common groupings::

    +91 98765 43210   +91-9876543210   (+91) 9876543210   0091 9876543210
    09876543210       0 98765 43210    98765-43210        9876 543 210    987-654-3210

Scoring
* ``+91`` / ``0091`` prefix                  -> 0.85, always kept;
* ``0`` trunk prefix                          -> 0.7;
* bare 10 digits                              -> 0.6;
* landline ``0<STD>-<number>`` (11 digits)    -> 0.6, only when a phone cue is nearest.
For everything except the ``+91`` form, a *negative* cue nearest to the number (``order``,
``invoice``, ``txn``, ``a/c``, ``Rs`` ...) drops the match: ``Order 9876543210`` is an order id.
A number right after another country code (``+92 98...``) is dropped too.

The landline gate is ours rather than Presidio's context boost because the boost only sees
non-stopword lemmas, and spaCy lists ``call`` as a stopword.
"""

from __future__ import annotations

import re
from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer, RecognizerResult

from ._context import ContextCues, pattern_name

_SEP = r"[ \-]"
# 10-digit mobile body: contiguous, 5-5, 4-3-3 or 3-3-4
_BODY = (
    rf"(?:[6-9]\d{{9}}"
    rf"|[6-9]\d{{4}}{_SEP}\d{{5}}"
    rf"|[6-9]\d{{3}}{_SEP}\d{{3}}{_SEP}\d{{3}}"
    rf"|[6-9]\d{{2}}{_SEP}\d{{3}}{_SEP}\d{{4}})"
)
_END = r"(?!\d)(?![\-.]\d)"

PHONE_INTL_REGEX = rf"(?:(?<![\w+])\+\s?91|(?<![\w+])0091|\(\+91\))[ \-]?{_BODY}{_END}"
PHONE_TRUNK_REGEX = rf"(?<![\w+\-.])0[ \-]?{_BODY}{_END}"
PHONE_BARE_REGEX = rf"(?<![\w+\-.]){_BODY}{_END}"
LANDLINE_REGEX = r"(?<![\w+\-.])0[1-9]\d{1,3}[ \-]\d{6,8}" + _END

_FOREIGN_PREFIX = re.compile(r"\+\s?(?!91\b)\d{1,3}[ \-]?$")

INTL = "IN_PHONE (+91)"
LANDLINE = "IN_PHONE (landline)"

PHONE_CUES = ContextCues(
    positive=[
        "phone", "mobile", "mob", "cell", "call", "contact", "whatsapp", "wa", "ph", "phn",
        "tel", "telephone", "landline", "sms", "text", "msg", "message", "reach", "dial",
        "ring", "linked", "registered mobile", "number pe", "no pe",
    ],
    negative=[
        "order", "invoice", "inv", "bill", "txn", "transaction", "ref", "reference", "utr",
        "rrn", "tracking", "awb", "pnr", "booking", "ticket", "policy", "claim", "account",
        "acct", "acc", "a/c", "ac no", "khata", "aadhaar", "aadhar", "pan", "gst", "gstin",
        "rs", "inr", "₹", "amount", "amt", "price", "total", "balance", "emi", "salary",
        "serial", "imei", "sku", "isbn", "roll", "registration", "reg", "application",
        "consumer", "folio", "challan", "receipt",
    ],
    before=5,
    after=3,
)


class InPhoneRecognizer(PatternRecognizer):
    """Indian mobile and landline numbers, with negative-context filtering."""

    PATTERNS = [
        Pattern(INTL, PHONE_INTL_REGEX, 0.85),
        Pattern("IN_PHONE (0 prefix)", PHONE_TRUNK_REGEX, 0.7),
        Pattern("IN_PHONE (bare)", PHONE_BARE_REGEX, 0.6),
        Pattern(LANDLINE, LANDLINE_REGEX, 0.6),
    ]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "IN_PHONE",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or PHONE_CUES.single_words(),
            supported_language=supported_language,
            name=name or "InPhoneRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        digits = "".join(c for c in pattern_text if c.isdigit())
        if len(set(digits[-10:])) == 1:  # 9999999999, 8888888888 ... placeholders
            return False
        return None

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        kept = []
        for r in results:
            name = pattern_name(r)
            if name == INTL:
                kept.append(r)
                continue
            if _FOREIGN_PREFIX.search(text, max(0, r.start - 6), r.start):
                continue
            cue = PHONE_CUES.nearest(text, r.start, r.end)
            if name == LANDLINE:
                digits = sum(c.isdigit() for c in text[r.start : r.end])
                if digits != 11 or cue is not True:
                    continue
            if cue is False:
                continue
            kept.append(r)
        return kept
