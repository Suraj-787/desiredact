"""Indian driving licence number recognizer (IN_DL).

Sarathi format (post-2012, 15 characters)::

    SS RR YYYY NNNNNNN      e.g.  KA01 20150001234,  MH-12-2011-0012345,  DL0420110012345
    |  |  |    +- 7-digit serial
    |  |  +------ year of issue
    |  +--------- 2-digit RTO code
    +------------ state / UT code

Validation drops matches whose state code is not an Indian state/UT code or whose year is not
1950..current year. Valid matches score 0.6 (the 15-character shape with a real state code and
plausible year is rare by accident); a context word (``DL``, ``licence``, ``driving``) adds the
engine's context boost on top.
"""

from __future__ import annotations

import datetime
import re
from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer

STATE_CODES = frozenset(
    """AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB
    PY RJ SK TN TR TS TG UK UA UP WB""".split()
)

DL_REGEX = r"(?<![\w\-])[A-Z]{2}[ \-]?\d{2}[ \-]?(?:19|20)\d{2}[ \-]?\d{7}(?![\w\-])"
_PARSE = re.compile(r"([A-Z]{2})[ \-]?(\d{2})[ \-]?(\d{4})[ \-]?(\d{7})", re.IGNORECASE)
_MIN_YEAR = 1950


class InDrivingLicenceRecognizer(PatternRecognizer):
    """15-character Indian driving licence numbers with state-code and year validation."""

    PATTERNS = [Pattern("IN_DL", DL_REGEX, 0.6)]
    CONTEXT = ["dl", "licence", "license", "driving", "driver", "sarathi", "lic"]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "IN_DL",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or self.CONTEXT,
            supported_language=supported_language,
            name=name or "InDrivingLicenceRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        m = _PARSE.fullmatch(pattern_text)
        if not m:
            return False
        state, rto, year, serial = m.groups()
        if state.upper() not in STATE_CODES or rto == "00" or set(serial) == {"0"}:
            return False
        if not _MIN_YEAR <= int(year) <= datetime.date.today().year:
            return False
        return None
