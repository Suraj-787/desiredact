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
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, List, Optional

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


def token_of(m: "re.Match") -> str:
    """Canonical token (``[PAN_1]``) for a match of a token pattern, bracketed or bare."""
    label, number = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return _canonical(label, number)


def session_pattern(vault: Vault) -> re.Pattern:
    """Pattern restore() uses for this vault: only the labels the session has issued."""
    return _token_pattern(vault.labels())


# Any bracketed upper-case [WORD_N] / [TWO_WORDS_N], whether or not it is one of our labels.
_GENERIC_TOKEN = re.compile(r"\[\s*([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*)_(\d{1,6})\s*\]")


@dataclass(frozen=True)
class RestoreReport:
    """Outcome of restoring one reply. Token lists hold canonical tokens, never values.

    * ``restored``: tokens found in the reply and replaced (unique, in order of appearance);
    * ``missing``:  tokens that were sent (``expected``) but never appear in the reply;
    * ``unknown``:  token-shaped text in the reply that the session's vault does not hold
      (invented ``[PAN_9]``, a label the session never used, ``[FOO_1]``); left unchanged.
    """

    text: str
    restored: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    unknown: List[str] = field(default_factory=list)


def _unique(items: Iterable[str]) -> List[str]:
    return list(dict.fromkeys(items))


def _unknown_tokens(text: str, vault: Optional[Vault]) -> List[str]:
    def known(token: str) -> bool:
        return vault is not None and token in vault

    found = []
    for m in token_like_pattern().finditer(text):
        found.append((m.start(), token_of(m)))
    for m in _GENERIC_TOKEN.finditer(text):
        found.append((m.start(), format_token(m.group(1), int(m.group(2)))))
    return _unique(t for _, t in sorted(found) if not known(t))


def restore_with_report(
    text: str,
    session_id: str,
    store: Optional[VaultStore] = None,
    expected: Optional[Iterable[str]] = None,
) -> RestoreReport:
    """Restore ``text`` and report which tokens were restored, missing and unknown.

    ``expected`` are the tokens sent with the prompt this reply answers (e.g. the ``token``
    fields returned by ``redact``); by default every token in the session's vault.
    """
    vault: Optional[Vault] = (store if store is not None else default_store).peek(session_id)
    if vault is None:
        logger.warning("restore: unknown or expired session; text returned unchanged")
    expected_list = _unique(expected) if expected is not None else (vault.tokens() if vault else [])
    unknown = _unknown_tokens(text, vault) if text else []
    if not text or vault is None or len(vault) == 0:
        return RestoreReport(text, [], expected_list, unknown)

    restored: List[str] = []

    def replace(m: re.Match) -> str:
        token = token_of(m)
        value = vault.value(token)
        if value is None:
            return m.group(0)
        restored.append(token)
        logger.debug("restored %s at %d-%d", token, m.start(), m.end())
        return value

    out = session_pattern(vault).sub(replace, text)
    restored = _unique(restored)
    seen = set(restored)
    missing = [t for t in expected_list if t not in seen]
    if missing or unknown:  # counts only: token names are safe to log, values are not
        logger.debug("restore: %d missing, %d unknown tokens", len(missing), len(unknown))
    return RestoreReport(out, restored, missing, unknown)


def restore(text: str, session_id: str, store: Optional[VaultStore] = None) -> str:
    """Put the session's real values back in place of tokens in ``text``."""
    return restore_with_report(text, session_id, store).text
