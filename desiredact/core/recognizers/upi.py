"""UPI virtual payment address (VPA) recognizer.

A UPI ID looks like ``handle@psp``. The handle is free-form (name, phone number, ...);
the PSP suffix comes from a closed set issued by NPCI-registered apps and banks.
Requiring a known PSP is what separates UPI IDs from e-mail addresses: ``name@gmail.com``
has no known PSP and ``support@paytm.com`` continues into a domain, so neither matches.
"""

from __future__ import annotations

import re
from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer

# Known UPI PSP handles (lower-case). Extend this list; the regex is built from it.
UPI_PSP_HANDLES: tuple[str, ...] = (
    # Google Pay
    "okhdfcbank", "okicici", "oksbi", "okaxis",
    # PhonePe
    "ybl", "ibl", "axl",
    # Paytm
    "paytm", "ptyes", "ptaxis", "pthdfc", "ptsbi",
    # Amazon Pay
    "apl", "yapl", "rapl",
    # WhatsApp Pay
    "waicici", "wahdfcbank", "wasbi", "waaxis",
    # Other apps
    "upi", "ikwik", "freecharge", "jupiteraxis", "fbl", "fam", "slice", "sliceaxis",
    "abfspay", "axisbank", "axisb", "yesbank", "yesbankltd", "yespay", "timecosmos",
    "naviaxis", "superyes", "goaxb", "tapicici", "pingpay", "cred", "mairtel",
    # Bank handles
    "icici", "hdfcbank", "hdfcbankjd", "sbi", "kotak", "kmbl", "axisbb", "idfcbank",
    "idfcfirst", "indus", "federal", "barodampay", "pnb", "unionbank", "uboi", "cnrb",
    "boi", "aubank", "dbs", "airtel", "airtelpaymentsbank", "jio", "postbank",
    "rbl", "equitas", "kvb", "kbl", "sib", "tmb", "dcb", "citi", "hsbc", "sc",
    "indianbank", "iob", "centralbank", "mahb", "psb", "ucobank", "allbank",
    "csbpay", "jsb", "nsdl", "hsbc", "bandhan", "esaf", "ujjivan",
)

_PSP_ALT = "|".join(sorted({re.escape(p) for p in UPI_PSP_HANDLES}, key=len, reverse=True))

# handle: starts and ends alphanumeric, may contain . _ - inside (max 256 chars total)
# psp: from the list, and must NOT continue into a domain (``@paytm.com``) or another word.
UPI_REGEX = (
    r"(?<![\w.+\-@])"
    r"[a-z0-9](?:[a-z0-9._\-]{0,254}[a-z0-9])?"
    rf"@(?:{_PSP_ALT})"
    r"(?![\w\-@])(?!\.[a-z0-9])"
)


class UpiIdRecognizer(PatternRecognizer):
    """Detect UPI IDs (``handle@psp``) with a known PSP suffix."""

    PATTERNS = [Pattern("UPI_ID (known PSP)", UPI_REGEX, 0.85)]
    # Whole-word context, single tokens only (multi-word phrases cannot match one lemma).
    CONTEXT = ["upi", "vpa", "gpay", "phonepe", "paytm", "bhim", "pay", "send", "transfer", "collect"]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "UPI_ID",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or self.CONTEXT,
            supported_language=supported_language,
            name=name or "UpiIdRecognizer",
        )
