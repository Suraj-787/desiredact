"""redact(text, session_id) -> (clean_text, entities).

Detected spans are replaced by vault tokens (``[PAN_1]``); the same value gets the same token for
the whole session, so multi-turn conversations stay consistent and a re-sent history redacts to
the same tokens. The returned entity records carry type, token, positions and score, never the
raw value.

Token-shaped text in the user's own message (``[PAN_1]``, ``PAN_1``, ``[ pan 1 ]`` ...) is
escaped: it is stored in the vault as a ``LITERAL`` and sent as ``[LITERAL_N]``. Otherwise a
literal ``[PAN_1]`` would come back from restore() as the session's real PAN.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Iterable, List, Optional, Tuple

from presidio_analyzer import RecognizerResult

from .engine import analyze
from .restore import token_like_pattern
from .vault import LITERAL, VaultStore, default_store

logger = logging.getLogger(__name__)


def _overlaps(a: RecognizerResult, b: RecognizerResult) -> bool:
    return a.start < b.end and b.start < a.end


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
) -> Tuple[str, List[RedactedEntity]]:
    """Replace PII in ``text`` with session tokens; returns the clean text and what was replaced."""
    vault = (store if store is not None else default_store).get(session_id)
    if not text:
        return text, []
    literals = [
        RecognizerResult(LITERAL, m.start(), m.end(), 1.0) for m in token_like_pattern().finditer(text)
    ]
    found = analyze(text, entities=entities, score_threshold=score_threshold)
    results = sorted(
        literals + [r for r in found if not any(_overlaps(r, lit) for lit in literals)],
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
