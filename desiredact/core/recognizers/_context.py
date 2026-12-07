"""Nearest-cue context rules on raw text.

Presidio's context enhancer matches spaCy lemmas and can only *raise* a score. Two things it
cannot do, which several Indian entities need:

* phrases spaCy splits apart: ``a/c`` -> ``a / c``, ``acc.no``, ``pin-code``;
* *negative* cues: ``order no 9876543210`` is not a phone number, ``Rs 560034`` is not a PIN.

``ContextCues.nearest`` tokenises the raw text around a match and returns the polarity of the
cue closest to it: first scanning the words before the match (nearest first), then the words
after it in the same clause. At a given position the longest matching cue wins, so ``upi pin``
(negative) beats ``pin`` (positive), and on a tie the negative cue wins. Words that are neither
(``my``, ``is``, ``number``, ``no``) are skipped, so ``mobile number is 98...`` still finds
``mobile``.
"""

from __future__ import annotations

import re
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

# Words: letters/digits, joined by "/" or "'" (a/c, d'souza); "." and "-" split (acc.no, pin-code).
_TOKEN_RE = re.compile(r"[^\W_]+(?:[/'][^\W_]+)*|[₹#]", re.UNICODE)
_SCAN_CHARS = 160  # how far to look in each direction before tokenising
_CLAUSE_END = re.compile(r"[,;!?\n]|\.(?:\s|$)")


def tokens(text: str) -> List[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def _terms(words: Iterable[str]) -> List[Tuple[str, ...]]:
    return sorted({tuple(w.lower().split()) for w in words}, key=len, reverse=True)


class ContextCues:
    """Positive / negative cue vocabularies plus a window size."""

    def __init__(
        self,
        positive: Iterable[str],
        negative: Iterable[str] = (),
        before: int = 6,
        after: int = 4,
        positive_token: Optional[Callable[[str], bool]] = None,
        positive_token_reach: int = 2,
    ) -> None:
        self.positive = _terms(positive)
        self.negative = _terms(negative)
        self.before = before
        self.after = after
        # optional extra test for single tokens (e.g. a city name), only counted within
        # `positive_token_reach` tokens of the match: "Bengaluru 560034" is an address,
        # "OTP for Bengaluru login: 482913" is not
        self.positive_token = positive_token
        self.positive_token_reach = positive_token_reach

    def _hit(self, toks: Sequence[str], i: int, ending: bool, distance: int) -> Optional[bool]:
        """Polarity of the longest cue ending (or starting) at index i, else None."""
        best_len, best = 0, None
        for polarity, terms in ((False, self.negative), (True, self.positive)):
            for term in terms:
                n = len(term)
                if n < best_len or (n == best_len and best is False):
                    continue
                window = toks[i - n + 1 : i + 1] if ending else toks[i : i + n]
                if i - n + 1 < 0 and ending:
                    continue
                if tuple(window) == term:
                    best_len, best = n, polarity
        if (
            best is None
            and self.positive_token
            and distance < self.positive_token_reach
            and self.positive_token(toks[i])
        ):
            return True
        return best

    def nearest(self, text: str, start: int, end: int) -> Optional[bool]:
        """True = positive cue nearest, False = negative cue nearest, None = no cue."""
        before = tokens(text[max(0, start - _SCAN_CHARS) : start])[-self.before :]
        for i in range(len(before) - 1, -1, -1):
            hit = self._hit(before, i, ending=True, distance=len(before) - 1 - i)
            if hit is not None:
                return hit
        # after the match, only look within the same clause: in "98765 43210, order id 4471"
        # the "order" cue belongs to the next number
        tail = _CLAUSE_END.split(text[end : end + _SCAN_CHARS], maxsplit=1)[0]
        after = tokens(tail)[: self.after]
        for i in range(len(after)):
            hit = self._hit(after, i, ending=False, distance=i)
            if hit is not None:
                return hit
        return None

    def single_words(self) -> List[str]:
        """Single-token positive cues, handed to Presidio's lemma enhancer as `context`."""
        return sorted(t[0] for t in self.positive if len(t) == 1 and "/" not in t[0])


def pattern_name(result) -> str:
    expl = getattr(result, "analysis_explanation", None)
    return getattr(expl, "pattern_name", "") or ""
