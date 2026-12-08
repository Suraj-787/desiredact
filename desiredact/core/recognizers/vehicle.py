"""Indian vehicle registration numbers (IN_VEHICLE_REGISTRATION).

Replaces Presidio's ``InVehicleRegistrationRecognizer`` in our engine (the B1 baseline keeps
Presidio's). Presidio's patterns only match the compact form (``KA01AB1234``); in chat, plates
are written the way they are painted, with spaces or dashes, and that form was never detected.
Its validator also returns ``None`` (keep) for an unknown state code, so ``QQ01AB1234`` passed.

Formats::

    KA 01 AB 1234   KA-01-AB-1234   KA.01.AB.1234   KA01AB1234     standard: state, RTO, series
    MH 12 A 1234    MH12A1234                                       one-letter series
    DL 3C AB 1234   DL 10 CA 1234   DL3CAB1234                      Delhi: 1-2 digit RTO and a
                                                                    category letter (C, S, E ...)
    22 BH 1234 AA   22BH1234AA                                      Bharat series: year, BH, serial

The state code must be an Indian state / UT code, the serial must not be all zeros.

Scores:
    0.85  upper case, 4-digit serial, written with separators (KA 01 AB 1234), or BH series
    0.7   upper case, 4-digit serial, compact (KA01AB1234)
    0.3   lower case, or a 1-3 digit serial (ka01ab1234, MH 12 AB 123): needs a context word
          (gaadi, car, bike, number plate, RC, challan ...) to pass the 0.5 threshold
"""

from __future__ import annotations

import re
from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer, RecognizerResult

from .driving_licence import STATE_CODES

ENTITY = "IN_VEHICLE_REGISTRATION"

_SEP = r"[ \-.]?"
_STANDARD = (
    r"(?<![\w\-/.])(?P<state>[A-Z]{2})" + _SEP + r"(?P<rto>\d{1,2})" + _SEP
    + r"(?P<series>[A-Z]{1,3}(?:" + _SEP + r"[A-Z]{1,2})?)" + _SEP
    + r"(?P<serial>\d{1,4})(?![\w\-/]|\.\d)"
)
_BH = (
    r"(?<![\w\-/.])(?P<year>\d{2})" + _SEP + r"BH" + _SEP + r"(?P<serial>\d{4})" + _SEP
    + r"(?P<series>[A-Z]{1,2})(?![\w\-/]|\.\d)"
)
_STANDARD_RE = re.compile(_STANDARD, re.IGNORECASE)
_BH_RE = re.compile(_BH, re.IGNORECASE)
# a separator anywhere in the plate (not counting the Delhi "3C" join)
_HAS_SEP = re.compile(r"[ \-.]")


def _score(text: str) -> Optional[float]:
    """Score for a matched plate, or None if it is not a valid plate."""
    upper = text == text.upper()
    m = _BH_RE.fullmatch(text)
    if m:
        if m.group("serial") == "0000" or not 21 <= int(m.group("year")) <= 99:
            return None
        return 0.85 if upper else 0.3
    m = _STANDARD_RE.fullmatch(text)
    if not m:
        return None
    state, rto, serial = m.group("state").upper(), m.group("rto"), m.group("serial")
    series = re.sub(r"[ \-.]", "", m.group("series"))
    if state not in STATE_CODES or int(rto) == 0 or int(serial) == 0:
        return None
    if len(series) > 4 or (len(series) == 4 and state != "DL"):
        return None
    if not upper or len(serial) < 4:
        return 0.3
    return 0.85 if _HAS_SEP.search(text) else 0.7


class InVehicleRegistrationRecognizer(PatternRecognizer):
    """Indian number plates in compact, spaced, dashed, Delhi and BH-series forms."""

    PATTERNS = [
        Pattern("IN_VEHICLE_REGISTRATION (standard)", _STANDARD, 0.3),
        Pattern("IN_VEHICLE_REGISTRATION (BH series)", _BH, 0.3),
    ]
    CONTEXT = [
        "vehicle", "car", "bike", "scooter", "scooty", "motorcycle", "gaadi", "gadi", "gaari",
        "gaddi", "plate", "registration", "reg", "rc", "rto", "challan", "parking", "fastag",
        "towed", "truck", "taxi", "cab", "auto", "activa",
    ]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = ENTITY,
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or self.CONTEXT,
            supported_language=supported_language,
            name=name or "DesiVehicleRegistrationRecognizer",
        )

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        kept = []
        for r in results:
            score = _score(text[r.start : r.end])
            if score is None:
                continue
            r.score = score
            if r.analysis_explanation:
                r.analysis_explanation.original_score = score
                r.analysis_explanation.score = score
            kept.append(r)
        return kept
