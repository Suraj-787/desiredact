"""IFSC (Indian Financial System Code) recognizer.

Format (RBI): 4-letter bank code + ``0`` (reserved) + 6-character branch code
(usually digits, sometimes letters, e.g. regional rural banks).

Two-tier scoring:
* bank code in ``KNOWN_BANK_CODES``  -> 0.85, accepted on its own;
* any other 4-letter prefix          -> 0.40, below the engine threshold (0.5), so it is
  only kept when a context word (IFSC, branch, bank, NEFT, ...) adds the context boost (+0.4).
This keeps order/product codes that happen to look like ``ABCD0XXXXXX`` from being redacted.
"""

from __future__ import annotations

from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer

KNOWN_BANK_CODES: tuple[str, ...] = (
    # Public sector
    "SBIN", "PUNB", "BARB", "CNRB", "UBIN", "BKID", "IDIB", "IOBA", "UCBA", "CBIN",
    "MAHB", "PSIB",
    # Private sector
    "HDFC", "ICIC", "UTIB", "KKBK", "YESB", "IDFB", "INDB", "FDRL", "KARB", "SIBL",
    "CIUB", "TMBL", "KVBL", "DCBL", "RATN", "BDBL", "CSBK", "IBKL", "JAKA", "DLXB",
    "NTBL", "LAVB",
    # Small finance / payments banks
    "AUBL", "ESFB", "UJVN", "EQUI", "SURY", "PYTM", "AIRP", "FINO", "IPOS", "JIOP",
    # Foreign banks
    "CITI", "HSBC", "SCBL", "DBSS", "DEUT", "BOFA",
)

_BANK_ALT = "|".join(KNOWN_BANK_CODES)

IFSC_KNOWN_BANK_REGEX = rf"\b(?:{_BANK_ALT})0[A-Z0-9]{{6}}\b"
IFSC_GENERIC_REGEX = r"\b[A-Z]{4}0[A-Z0-9]{6}\b"


class IfscRecognizer(PatternRecognizer):
    """Detect IFSC codes; unknown bank prefixes need banking context."""

    PATTERNS = [
        Pattern("IFSC (known bank)", IFSC_KNOWN_BANK_REGEX, 0.85),
        Pattern("IFSC (generic)", IFSC_GENERIC_REGEX, 0.4),
    ]
    CONTEXT = ["ifsc", "ifs", "branch", "bank", "neft", "rtgs", "imps", "beneficiary"]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "IFSC",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or self.CONTEXT,
            supported_language=supported_language,
            name=name or "IfscRecognizer",
        )
