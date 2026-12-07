"""redact(text, session_id) -> (clean_text, entities).

Detected spans are replaced by vault tokens (``[PAN_1]``); the same value gets the same token for
the whole session, so multi-turn conversations stay consistent and a re-sent history redacts to
the same tokens. The returned entity records carry type, token, positions and score, never the
raw value.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Iterable, List, Optional, Tuple

from .engine import analyze
from .vault import VaultStore, default_store

logger = logging.getLogger(__name__)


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
    results = analyze(text, entities=entities, score_threshold=score_threshold)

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
