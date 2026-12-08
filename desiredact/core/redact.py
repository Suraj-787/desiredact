"""redact(text, session_id) -> (clean_text, entities).

Detected spans are replaced by vault tokens (``[PAN_1]``); the same value gets the same token for
the whole session, so multi-turn conversations stay consistent and a re-sent history redacts to
the same tokens. The returned entity records carry type, token, positions and score, never the
raw value.

Token-shaped text in the user's own message (``[PAN_1]``, ``PAN_1``, ``[ pan 1 ]`` ...) is
escaped: it is stored in the vault as a ``LITERAL`` and sent as ``[LITERAL_N]``. Otherwise a
literal ``[PAN_1]`` would come back from restore() as the session's real PAN.

Session recall: values the session has already redacted are found again by exact match, before
the analyzer runs. A restored reply that is sent back as history puts values in new contexts
("please credit 50100234567890" has no "a/c" cue), where context-gated recognizers rightly stay
silent; recall keeps those values redacted, under the same tokens as the first turn.

Precedence when spans overlap: literal > recalled value > fresh detection.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
import re
from typing import Dict, Iterable, List, Optional, Tuple

from presidio_analyzer import RecognizerResult

from .engine import analyze
from .restore import token_like_pattern
from .vault import LITERAL, Vault, VaultStore, default_store

logger = logging.getLogger(__name__)


_MIN_RECALL_LEN = 3


def _overlaps(a: RecognizerResult, b: RecognizerResult) -> bool:
    return a.start < b.end and b.start < a.end


def _recall_pattern(entity_type: str, value: str) -> Optional[re.Pattern]:
    """Exact-match pattern for a known value, bounded so it never matches inside a longer
    word, number, e-mail or UPI id. PERSON is matched as typed or title-cased (case-sensitive),
    so a known "Ram" does not match "RAM"; other types ignore case (PAN, IFSC, e-mail ...)."""
    value = value.strip()
    if len(value) < _MIN_RECALL_LEN:
        return None
    bounds = r"(?<![\w@.\-+])({})(?![\w@]|[.\-]\w)"
    if entity_type == "PERSON":
        forms = sorted({value, value.title()}, key=len, reverse=True)
        return re.compile(bounds.format("|".join(re.escape(f) for f in forms)))
    return re.compile(bounds.format(re.escape(value)), re.IGNORECASE)


def _recalled(text: str, vault: Vault, entities: Optional[Iterable[str]]) -> List[RecognizerResult]:
    """Spans of values already in the session vault; longest first wins among overlaps."""
    wanted = set(entities) if entities is not None else None
    spans: List[RecognizerResult] = []
    for _, entity_type, value in vault.entries():
        if entity_type == LITERAL or (wanted is not None and entity_type not in wanted):
            continue
        pattern = _recall_pattern(entity_type, value)
        if pattern is None:
            continue
        spans.extend(RecognizerResult(entity_type, m.start(), m.end(), 1.0) for m in pattern.finditer(text))
    chosen: List[RecognizerResult] = []
    for r in sorted(spans, key=lambda r: (-(r.end - r.start), r.start)):
        if not any(_overlaps(r, c) for c in chosen):
            chosen.append(r)
    return chosen


@dataclass(frozen=True)
class RedactedEntity:
    entity_type: str
    token: str
    start: int  # span in the original text
    end: int
    clean_start: int  # span of the token in the redacted text
    clean_end: int
    score: float

    def to_dict(self) -> dict:
        return asdict(self)


def redact(
    text: str,
    session_id: str,
    store: Optional[VaultStore] = None,
    entities: Optional[Iterable[str]] = None,
    score_threshold: Optional[float] = None,
    taken: Optional[Dict[str, int]] = None,
) -> Tuple[str, List[RedactedEntity]]:
    """Replace PII in ``text`` with session tokens; returns the clean text and what was replaced.

    ``taken`` ({token label: highest number already used}, e.g. ``{"PAN": 1}``) makes new tokens
    start above numbers a client has already shown (``Vault.reserve``)."""
    vault = (store if store is not None else default_store).get(session_id)
    if taken:
        vault.reserve(taken)
    if not text:
        return text, []
    literals = [
        RecognizerResult(LITERAL, m.start(), m.end(), 1.0) for m in token_like_pattern().finditer(text)
    ]
    recalled = [r for r in _recalled(text, vault, entities) if not any(_overlaps(r, x) for x in literals)]
    claimed = literals + recalled
    found = analyze(text, entities=entities, score_threshold=score_threshold)
    results = sorted(
        claimed + [r for r in found if not any(_overlaps(r, c) for c in claimed)],
        key=lambda r: r.start,
    )

    pieces: List[str] = []
    records: List[RedactedEntity] = []
    pos = clean_pos = 0
    for r in results:  # non-overlapping, sorted by start
        before = text[pos : r.start]
        pieces.append(before)
        clean_pos += len(before)
        token = vault.tokenize(r.entity_type, text[r.start : r.end])
        pieces.append(token)
        records.append(
            RedactedEntity(
                entity_type=r.entity_type,
                token=token,
                start=r.start,
                end=r.end,
                clean_start=clean_pos,
                clean_end=clean_pos + len(token),
                score=round(r.score, 4),
            )
        )
        clean_pos += len(token)
        pos = r.end
        logger.debug("redacted %s at %d-%d as %s", r.entity_type, r.start, r.end, token)
    pieces.append(text[pos:])
    return "".join(pieces), records
