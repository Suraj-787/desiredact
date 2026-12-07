"""CLI: ``python -m desiredact.core "text"`` (or pipe text on stdin).

Shows the text with detected spans masked as ``<ENTITY_TYPE>`` and a table of
entity type / position / score / recognizer. Raw PII values are never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional, Sequence

from presidio_analyzer import RecognizerResult

from .engine import analyze


def _non_overlapping(results: List[RecognizerResult]) -> List[RecognizerResult]:
    """Pick spans for masking: highest score first, then longest; drop overlaps."""
    chosen: List[RecognizerResult] = []
    for r in sorted(results, key=lambda r: (-r.score, -(r.end - r.start), r.start)):
        if all(r.end <= c.start or r.start >= c.end for c in chosen):
            chosen.append(r)
    return sorted(chosen, key=lambda r: r.start)


def mask(text: str, results: List[RecognizerResult]) -> str:
    out, pos = [], 0
    for r in _non_overlapping(results):
        out.append(text[pos : r.start])
        out.append(f"<{r.entity_type}>")
        pos = r.end
    out.append(text[pos:])
    return "".join(out)


def _row(r: RecognizerResult) -> dict:
    recognizer = (r.recognition_metadata or {}).get("recognizer_name", "")
    return {
        "entity_type": r.entity_type,
        "start": r.start,
        "end": r.end,
        "score": round(r.score, 2),
        "recognizer": recognizer,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m desiredact.core",
        description="Detect Indian PII in text (values are masked, never printed).",
    )
    parser.add_argument("text", nargs="?", help="text to analyse (default: read stdin)")
    parser.add_argument("--threshold", type=float, default=None, help="score threshold (default 0.5)")
    parser.add_argument("--entities", default=None, help="comma-separated entity types to look for")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args(argv)

    text = args.text if args.text is not None else sys.stdin.read()
    entities = [e.strip() for e in args.entities.split(",") if e.strip()] if args.entities else None
    results = analyze(text, entities=entities, score_threshold=args.threshold)
    rows = [_row(r) for r in results]
    masked = mask(text, results)

    if args.json:
        print(json.dumps({"masked": masked, "entities": rows}, indent=2))
        return 0

    print(masked)
    print()
    if not rows:
        print("(no entities found)")
        return 0
    print(f"{'ENTITY':<26}{'START':>6}{'END':>6}{'SCORE':>7}  RECOGNIZER")
    for row in rows:
        print(
            f"{row['entity_type']:<26}{row['start']:>6}{row['end']:>6}"
            f"{row['score']:>7.2f}  {row['recognizer']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
