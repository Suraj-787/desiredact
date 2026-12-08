"""Indian passport numbers Presidio's pattern cannot match (IN_PASSPORT, complement).

Presidio's ``InPassportRecognizer`` (kept, unchanged) uses ``[A-Z][1-9]\\d\\s?\\d{4}[1-9]``: it
rejects every number whose first or last digit is 0, i.e. about one passport in five
(``J8369850``, ``K0123456``). Nothing in the passport numbering scheme forbids a 0 there. The
miss looked like a Hinglish problem ("passport J2788970 pe naam galat hai") because the
examples that failed happened to end in 0.

This recognizer accepts any letter + 7 digits (optionally ``A12 34567``), but only when a
passport cue is the *nearest* cue (``_context.ContextCues``, a hard gate like BANK_ACCOUNT):
on its own, a letter and seven digits is as likely an order or booking id. Matches Presidio
also finds are merged into one span by the engine.
"""

from __future__ import annotations

from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer, RecognizerResult

from ._context import ContextCues

PASSPORT_REGEX = r"(?<![\w\-/])[A-Z]\d{2} ?\d{5}(?![\w\-/])"

PASSPORT_CUES = ContextCues(
    positive=["passport", "passport no", "passport number", "ppt no", "passport num"],
    negative=[
        "order", "invoice", "bill", "txn", "transaction", "ref", "reference", "pnr", "booking",
        "ticket", "tracking", "awb", "policy", "claim", "customer id", "employee", "roll",
        "voucher", "coupon", "code", "otp", "file number", "file no",
    ],
    before=6,
    after=4,
)


class InPassportCueRecognizer(PatternRecognizer):
    """Letter + 7 digits next to a passport cue, including the 0s Presidio rejects."""

    PATTERNS = [Pattern("IN_PASSPORT (cue-gated)", PASSPORT_REGEX, 0.6)]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "IN_PASSPORT",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or PASSPORT_CUES.single_words(),
            supported_language=supported_language,
            name=name or "InPassportCueRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        digits = [c for c in pattern_text if c.isdigit()]
        return False if set(digits) == {"0"} else None

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        return [r for r in results if PASSPORT_CUES.nearest(text, r.start, r.end) is True]
