"""GSTIN with its mod-36 check character (IN_GSTIN).

Presidio's ``InGstinRecognizer`` validates the structure (state code 01-37, a PAN-shaped middle,
``Z`` in position 14) but accepts any character in position 15, the check character. This
subclass keeps all of Presidio's patterns and checks unchanged and adds that check:

* check character correct  -> Presidio's score (1.0 once its validator accepts it);
* check character wrong    -> 0.4, below the 0.5 threshold, so it is kept only next to a GST
  cue (``GSTIN``, ``GST number`` ... +0.4 context boost). Without a cue, a 15-character code
  with a wrong check character is most likely some other id. Next to a cue, it is most likely a
  GSTIN with a typo, and its middle 10 characters are still a real PAN, so it stays redacted.

Check character (GSTN): map 0-9A-Z to 0..35; weight the 14 characters 1, 2, 1, 2 ...; add
``p // 36 + p % 36`` for each product ``p``; the check is ``(36 - sum % 36) % 36``.
"""

from __future__ import annotations

import string
from typing import List, Optional

from presidio_analyzer import RecognizerResult
from presidio_analyzer.predefined_recognizers import InGstinRecognizer

_CHARS = string.digits + string.ascii_uppercase
UNCHECKED_SCORE = 0.4


def gstin_check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14.upper()):
        prod = _CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += prod // 36 + prod % 36
    return _CHARS[(36 - total % 36) % 36]


def gstin_check_ok(value: str) -> bool:
    value = "".join(c for c in value if c.isalnum()).upper()
    if len(value) != 15 or any(c not in _CHARS for c in value):
        return False
    return gstin_check_char(value[:14]) == value[14]


class InGstinChecksumRecognizer(InGstinRecognizer):
    """Presidio's GSTIN recognizer plus the check character."""

    def __init__(self, supported_language: str = "en", name: Optional[str] = None, **kwargs) -> None:
        super().__init__(
            supported_language=supported_language,
            name=name or "InGstinChecksumRecognizer",
            **kwargs,
        )

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        for r in results:
            if not gstin_check_ok(text[r.start : r.end]):
                r.score = min(r.score, UNCHECKED_SCORE)
                if r.analysis_explanation:
                    r.analysis_explanation.score = r.score
        return results
