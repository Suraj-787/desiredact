"""Aadhaar numbers with a negative-cue guard (IN_AADHAAR).

Presidio's ``InAadhaarRecognizer`` (subclassed; patterns, context and Verhoeff check unchanged)
reports any 12-digit number, contiguous or 4-4-4, that passes the Verhoeff check. One random
12-digit number in ten passes it, and UPI/IMPS UTR numbers, bank reference numbers, order ids
and invoice numbers are often exactly 12 digits (``UTR 4170 2398 5521``). Those were redacted
as Aadhaar.

A match is dropped when the *nearest* cue (``_context.ContextCues``, the D3 rule) is a
transaction / document cue: ``UTR``, ``ref``, ``txn``, ``transaction id``, ``order``,
``invoice``, ``PNR``. Aadhaar cues are positive, so they shadow a farther negative one
(``order ke liye aadhaar 2345 ...`` stays Aadhaar). With no cue, Presidio's behaviour is
unchanged.
"""

from __future__ import annotations

from typing import List, Optional

from presidio_analyzer import RecognizerResult
from presidio_analyzer.predefined_recognizers import InAadhaarRecognizer

from ._context import ContextCues

AADHAAR_CUES = ContextCues(
    positive=[
        "aadhaar", "aadhar", "adhar", "adhaar", "aadhaar no", "aadhaar number", "aadhaar card",
        "uid", "uidai",
    ],
    negative=["utr", "ref", "txn", "transaction id", "order", "invoice", "pnr"],
    before=6,
    after=4,
)


class InAadhaarCueGuardRecognizer(InAadhaarRecognizer):
    """Presidio's Aadhaar recognizer, minus numbers whose nearest cue is a transaction cue."""

    def __init__(self, supported_language: str = "en", name: Optional[str] = None, **kwargs) -> None:
        super().__init__(
            supported_language=supported_language,
            name=name or "InAadhaarCueGuardRecognizer",
            **kwargs,
        )

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        return [r for r in results if AADHAAR_CUES.nearest(text, r.start, r.end) is not False]
