"""Indian bank account number recognizer (BANK_ACCOUNT).

Indian account numbers are 9-18 digits with no public structure or checksum, so the digits
alone are indistinguishable from order ids, invoice numbers or phone numbers. The recognizer
therefore only reports a match when an account cue (``account``, ``a/c``, ``acc no``,
``khata``, ``beneficiary`` ...) is the *nearest* cue to the number. This is a hard gate inside
the recognizer, not a score boost, so it holds at any score threshold.

Cues are matched on raw text (see ``_context``) because spaCy splits ``a/c`` into three tokens.
"""

from __future__ import annotations

from typing import List, Optional

from presidio_analyzer import Pattern, PatternRecognizer, RecognizerResult

from ._context import ContextCues

ACCOUNT_REGEX = r"(?<![\w+\-.,/₹])\d{9,18}(?![\w\-]|[.,/]\d)"
# printed in groups of four, the last group shorter: 1234 5678 9012 (34), 1234 5678 901,
# 1234 5678 9 (9-18 digits in all, checked in validate_result)
ACCOUNT_GROUPED_REGEX = r"(?<![\w+\-.,/₹])\d{4}(?:[ \-]\d{4}){1,3}(?:[ \-]\d{1,4})?(?![\w\-]|[.,/]\d)"

ACCOUNT_CUES = ContextCues(
    positive=[
        "account", "acct", "acc", "a/c", "ac no", "ac number", "khata", "khaata",
        "beneficiary", "savings", "neft", "imps", "rtgs", "sb a/c", "ca a/c",
        # "bank" alone is too loose ("bank ka helpline 1800..."), the phrases are not
        "bank details", "bank detail", "bank info", "banking details", "bank a/c",
        "bank acc", "bank khata", "account details", "a/c details",
    ],
    negative=[
        "order", "invoice", "inv", "bill", "txn", "transaction", "ref", "reference", "utr",
        "rrn", "otp", "tracking", "awb", "pnr", "booking", "ticket", "policy", "claim",
        "phone", "mobile", "mob", "whatsapp", "call", "contact", "card", "credit card",
        "debit card", "aadhaar", "aadhar", "uid", "pan", "gst", "gstin", "rs", "inr", "₹",
        "amount", "amt", "price", "total", "balance", "emi", "salary", "pin", "pincode",
        "zip", "customer id", "crn", "cif", "consumer", "folio", "roll", "employee",
        "account id", "user id", "account balance",
    ],
    before=6,
    after=4,
)


class BankAccountRecognizer(PatternRecognizer):
    """9-18 digit account numbers, reported only next to an account cue."""

    PATTERNS = [
        Pattern("BANK_ACCOUNT (digits)", ACCOUNT_REGEX, 0.6),
        Pattern("BANK_ACCOUNT (grouped)", ACCOUNT_GROUPED_REGEX, 0.6),
    ]

    def __init__(
        self,
        patterns: Optional[List[Pattern]] = None,
        context: Optional[List[str]] = None,
        supported_language: str = "en",
        supported_entity: str = "BANK_ACCOUNT",
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns or self.PATTERNS,
            context=context or ACCOUNT_CUES.single_words(),
            supported_language=supported_language,
            name=name or "BankAccountRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        digits = [c for c in pattern_text if c.isdigit()]
        if not 9 <= len(digits) <= 18 or len(set(digits)) == 1:
            return False
        return None

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        return [r for r in results if ACCOUNT_CUES.nearest(text, r.start, r.end) is True]
