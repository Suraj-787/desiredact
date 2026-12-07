"""Restore tokens in a reply that arrives in pieces (a streamed LLM response).

A token can be split anywhere across chunks: ``[PA`` + ``N_1]``, ``\\[PAN\\`` + ``_1\\]``, or a
complete-looking ``PAN_1`` followed by ``0`` (really ``PAN_10``). ``StreamRestorer`` emits text
as soon as it can no longer become part of a token, and holds back only the tail that still can:

* a *partial* match of the restore pattern running to the end of the buffer (``[PA``, ``PAN_``,
  a trailing ``\\`` or ``{``), found with the ``regex`` module's partial matching, tried at
  every position where a token could begin;
* a *complete* match touching the end of the buffer, because one more character may extend or
  cancel it (``PAN_1`` + ``0``, ``{PAN_1}`` + ``}``, ``PAN_1`` + ``x``).

``flush()`` at the end of the stream restores whatever is still held.

Guarantee (tested at every split position): ``"".join(feed(c) for c in chunks) + flush()`` equals
``restore("".join(chunks))``. It uses the same pattern as ``restore``, and keeps the last emitted
raw character as context, because bare tokens must not follow a letter, digit, ``_`` or ``\\``.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

import regex

from .restore import RestoreReport, restore_with_report, session_pattern, token_of
from .vault import Vault, VaultStore, default_store

# Where a token can begin: an opening bracket / brace / angle / backslash, or (bare form) an
# upper-case label letter.
_CAN_START = regex.compile(r"[\[<{\\A-Z]")


class StreamRestorer:
    """Restore one streamed text (one choice of one reply) for a session."""

    def __init__(self, session_id: str, store: Optional[VaultStore] = None) -> None:
        self.session_id = session_id
        self.store = store if store is not None else default_store
        vault = self.store.peek(session_id)
        self._vault: Optional[Vault] = vault if vault is not None and len(vault) else None
        self._pattern = (
            regex.compile(session_pattern(self._vault).pattern, regex.IGNORECASE | regex.V0)
            if self._vault is not None
            else None
        )
        self._held = ""  # raw text received but not emitted yet
        self._prev = ""  # last raw character emitted (lookbehind context)
        self._raw: List[str] = []

    @property
    def held(self) -> int:
        """Number of characters currently held back."""
        return len(self._held)

    @property
    def raw_text(self) -> str:
        """Everything fed so far, unrestored (tokens only, never real values)."""
        return "".join(self._raw)

    def feed(self, chunk: str) -> str:
        """Add the next piece of the reply; returns the restored text that is now safe to show."""
        if not chunk:
            return ""
        self._raw.append(chunk)
        self._held += chunk
        return self._drain(final=False)

    def flush(self) -> str:
        """End of stream: restore and return everything still held."""
        return self._drain(final=True)

    def report(self, expected: Optional[Iterable[str]] = None) -> RestoreReport:
        """Restore report for the whole streamed text (same as non-streaming ``restore``)."""
        return restore_with_report(self.raw_text, self.session_id, self.store, expected=expected)

    def _hold_point(self, s: str, pos: int) -> int:
        """Earliest index >= pos from which the text could still become (or extend) a token.

        Checked position by position: a partial *search* is not enough, because ``regex`` then
        prefers a complete match further on (``PAN_1`` inside ``[PAN_1``) over an earlier
        partial one (``[PAN_1`` waiting for its ``]``)."""
        for c in _CAN_START.finditer(s, pos):
            m = self._pattern.match(s, c.start(), partial=True)
            if m is not None and (m.partial or m.end() == len(s)):
                return c.start()
        return len(s)

    def _drain(self, final: bool) -> str:
        if not self._held:
            return ""
        if self._pattern is None:  # nothing to restore in this session
            out, self._held = self._held, ""
            return out
        s = self._prev + self._held
        start = pos = len(self._prev)
        hold = len(s) if final else self._hold_point(s, pos)
        out: List[str] = []
        for m in self._pattern.finditer(s, pos):
            if m.start() >= hold:
                break
            if m.end() > hold:  # never cut a match in two: hold it back whole
                hold = m.start()
                break
            out.append(s[pos : m.start()])
            value = self._vault.value(token_of(m))
            out.append(m.group(0) if value is None else value)
            pos = m.end()
        out.append(s[pos:hold])
        if hold > start:
            self._prev = s[hold - 1]
        self._held = s[hold:]
        return "".join(out)
