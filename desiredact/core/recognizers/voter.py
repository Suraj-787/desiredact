"""Old state-format voter ID (EPIC) numbers (IN_VOTER, complement).

Presidio's ``InVoterRecognizer`` (kept, unchanged) matches the current national EPIC format,
3 letters + 7 digits (``ABC1234567``). Cards issued before it carry a state-format number that
is still printed on many cards in use::

    KA/04/032/123456      state / assembly constituency / part number / serial
    UP/72/356/0012345     (some states print a 3-digit constituency or a 7-digit serial)

The state code must be an Indian state / UT code (same list as IN_DL). The slash-separated
layout with a valid state code is rare by accident, so a match scores 0.6 on its own; a voter
cue (voter, EPIC, election ...) adds the context boost.
"""

from __future__ import annotations

import re
from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer

from .driving_licence import STATE_CODES

OLD_EPIC_REGEX = r"(?<![\w/\-])[A-Z]{2}\s?/\s?\d{2,3}\s?/\s?\d{3}\s?/\s?\d{6,7}(?![\w/\-])"
_STATE = re.compile(r"[A-Za-z]{2}")


class InVoterOldFormatRecognizer(PatternRecognizer):
    """State-format EPIC numbers: SS/NN/NNN/NNNNNN."""

    PATTERNS = [Pattern("IN_VOTER (old state format)", OLD_EPIC_REGEX, 0.6)]
    CONTEXT = ["voter", "epic", "election", "elector", "electoral", "matdata", "vote"]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "IN_VOTER",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or self.CONTEXT,
            supported_language=supported_language,
            name=name or "InVoterOldFormatRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        state = _STATE.match(pattern_text).group().upper()
        serial = pattern_text.rsplit("/", 1)[-1].strip()
        if state not in STATE_CODES or set(serial) == {"0"}:
            return False
        return None
