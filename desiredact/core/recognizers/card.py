"""Payment card numbers (CREDIT_CARD) with a shape-or-context guard.

Presidio's ``CreditCardRecognizer`` (subclassed, patterns and Luhn check unchanged) reports any
13-19 digit run that passes the Luhn check. One random digit string in ten passes Luhn, so
Indian order ids, tracking numbers and account numbers were redacted as cards
(``My order 10868074784586 hasn't arrived``). A match is kept only if

* it is written like a card, 4-4-4-4 (or 4-4-4-1..7) or Amex 4-6-5, with the same separator
  throughout, and the nearest cue is not a negative one (order, txn, account ...); or
* a card cue (card, credit, debit, visa, rupay ...) is the nearest cue, whatever the shape.
"""

from __future__ import annotations

import re
from typing import List, Optional

from presidio_analyzer import RecognizerResult
from presidio_analyzer.predefined_recognizers import CreditCardRecognizer

from ._context import ContextCues

_CARD_GROUPED = re.compile(r"\d{4}([ \-])\d{4}\1\d{4}\1\d{1,7}|\d{4}([ \-])\d{6}\2\d{5}")

CARD_CUES = ContextCues(
    positive=[
        "card", "cards", "credit", "debit", "cc", "visa", "mastercard", "master card", "rupay",
        "amex", "american express", "maestro", "diners", "discover", "card no", "card number",
        "cvv", "expiry",
    ],
    negative=[
        "order", "invoice", "inv", "bill", "txn", "transaction", "ref", "reference", "utr",
        "rrn", "tracking", "awb", "pnr", "booking", "ticket", "policy", "claim", "account",
        "acct", "acc", "a/c", "ac no", "khata", "aadhaar", "aadhar", "phone", "mobile",
        "imei", "serial", "sku", "isbn", "consumer", "customer id", "folio", "application",
        "registration", "roll",
    ],
    before=6,
    after=3,
)


class GuardedCreditCardRecognizer(CreditCardRecognizer):
    """Luhn-valid card numbers that are grouped like a card or sit next to a card cue."""

    def __init__(self, supported_language: str = "en", name: Optional[str] = None, **kwargs) -> None:
        super().__init__(
            supported_language=supported_language,
            name=name or "GuardedCreditCardRecognizer",
            **kwargs,
        )

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        kept = []
        for r in super().analyze(text, entities, nlp_artifacts, regex_flags):
            cue = CARD_CUES.nearest(text, r.start, r.end)
            grouped = _CARD_GROUPED.fullmatch(text[r.start : r.end]) is not None
            if cue is True or (grouped and cue is None):
                kept.append(r)
        return kept
