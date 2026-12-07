"""restore(text, session_id) -> text with the session's tokens replaced by the real values.

LLMs repeat, reorder and slightly reformat tokens. Accepted forms of ``[PAN_1]``:

* bracketed, with loose spacing / separators / case:
  ``[PAN_1]``  ``[ PAN_1 ]``  ``[pan_1]``  ``[PAN 1]``  ``[PAN-1]``  ``[PAN_01]``
  ``<PAN_1>``  ``{PAN_1}``  ``{{PAN_1}}``  and Markdown-escaped ``\\[PAN\\_1\\]``;
  multi-word labels may change their inner separator: ``[BANK ACCOUNT_1]``;
* bare, only upper-case and with an underscore (escaped or not): ``PAN_1``, ``PAN\\_1``.
  Bare ``PAN 1`` and lower-case ``pan_1`` are left alone: such text occurs naturally, and in
  code ``phone_1`` / ``self.pan_1`` are identifiers the LLM made up.

Tokens inside Markdown code (fenced, indented, inline) are restored like any other text.

Only labels and numbers that exist in the session's vault are replaced; anything else
(``[PAN_9]``, ``[FOO_1]``) is left as it is. Token-shaped text the *user* typed never reaches
this point as-is: redact() stores it as a ``[LITERAL_N]`` token whose value is the literal
text. Replacement is a single regex pass, so a restored value is never itself restored again.
Surrounding parentheses / Markdown are kept:
``(PAN_1)`` -> ``(ABCPK1234F)``, ``**[PAN_1]**`` -> ``**ABCPK1234F**``.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Iterable, List, Optional, Tuple

from .vault import TOKEN_LABELS, Vault, VaultStore, default_store, format_token

logger = logging.getLogger(__name__)

_LABEL_SEP = r"(?:[ _\-]|\\_)"
_BRACKET_SEP = r"(?:\s*(?:_|\\_|-)\s*|\s+)"
_BARE_SEP = r"(?:_|\\_)"
_OPEN = r"(?:\\?\[|<|\{\{?)"
_CLOSE = r"(?:\\?\]|>|\}\}?)"


def _label_regex(labels: Iterable[str]) -> str:
    alts = sorted(set(labels), key=len, reverse=True)
    return "|".join(_LABEL_SEP.join(re.escape(part) for part in label.split("_")) for label in alts)


@lru_cache(maxsize=1)
def token_like_pattern() -> re.Pattern:
    """Every form restore() could ever match, for any label a session can hold."""
    return _token_pattern(TOKEN_LABELS.values())


def _token_pattern(labels: Iterable[str]) -> re.Pattern:
    lab = _label_regex(labels)
    return re.compile(
        rf"{_OPEN}\s*({lab}){_BRACKET_SEP}(\d{{1,6}})\s*{_CLOSE}"
        # bare form: label must be upper-case as issued, so code identifiers the LLM invents
        # (phone_1, self.pan_1) are not overwritten with real values
        rf"|(?<![A-Za-z0-9_\\])(?-i:({lab})){_BARE_SEP}(\d{{1,6}})(?![0-9A-Za-z])",
        re.IGNORECASE,
    )


def _canonical(label_text: str, number: str) -> str:
    label = re.sub(r"(?:\\_|[ _\-])+", "_", label_text).upper()
    return format_token(label, int(number))


def restore_with_report(
    text: str, session_id: str, store: Optional[VaultStore] = None
) -> Tuple[str, List[str]]:
    """Like ``restore`` but also returns the canonical tokens that were restored, in order."""
    vault: Optional[Vault] = (store if store is not None else default_store).peek(session_id)
    if not text or vault is None or len(vault) == 0:
        if vault is None:
            logger.warning("restore: unknown or expired session; text returned unchanged")
        return text, []

    restored: List[str] = []

    def replace(m: re.Match) -> str:
        label, number = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        token = _canonical(label, number)
        value = vault.value(token)
        if value is None:
            return m.group(0)
        restored.append(token)
        logger.debug("restored %s at %d-%d", token, m.start(), m.end())
        return value

    out = _token_pattern(vault.labels()).sub(replace, text)
    return out, restored


def restore(text: str, session_id: str, store: Optional[VaultStore] = None) -> str:
    """Put the session's real values back in place of tokens in ``text``."""
    return restore_with_report(text, session_id, store)[0]
