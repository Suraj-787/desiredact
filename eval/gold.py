"""Gold-label file format shared by the synthetic set and the hand-written held-out set.

One JSON object per line:

    {"id": "syn-0001",
     "text": "My PAN is ABCPK1234F",
     "kind": "positive" | "hard_negative",
     "lang": "en" | "hinglish" | "kn" | "hi",
     "entities":  [{"start": 10, "end": 20, "label": "IN_PAN", "text": "ABCPK1234F"}],
     "negatives": [{"start": .., "end": .., "type": "ORDER_ID", "text": ".."}]}

`entities` are the gold PII spans (character offsets into `text`, end exclusive).
`negatives` are optional: spans that look like PII but are not (order IDs, OTPs, ...). They are
not used for scoring; they only explain false positives in the error analysis.
Extra keys (template, fmt, src, ...) are allowed and ignored by the scorer.

CLI:
    python -m eval.gold check eval/data/synthetic.jsonl
    python -m eval.gold fill  eval/handwritten.jsonl     # add start/end from "text" (in place)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LABELS = (
    "PERSON",
    "IN_PHONE",
    "EMAIL_ADDRESS",
    "UPI_ID",
    "IN_AADHAAR",
    "IN_PAN",
    "IN_PASSPORT",
    "IN_VOTER",
    "IN_GSTIN",
    "IN_VEHICLE_REGISTRATION",
    "IN_DL",
    "IFSC",
    "BANK_ACCOUNT",
    "PIN_CODE",
)
KINDS = ("positive", "hard_negative")


def load_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def save_jsonl(records: list[dict], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def validate_record(rec: dict) -> list[str]:
    """Return a list of problems (empty if the record is valid)."""
    errs: list[str] = []
    rid = rec.get("id", "?")
    text = rec.get("text")
    if not isinstance(text, str) or not text:
        return [f"{rid}: missing text"]
    if rec.get("kind") not in KINDS:
        errs.append(f"{rid}: kind must be one of {KINDS}")
    spans = []
    for e in rec.get("entities", []):
        s, t, lab = e.get("start"), e.get("end"), e.get("label")
        if lab not in LABELS:
            errs.append(f"{rid}: unknown label {lab!r}")
        if not (isinstance(s, int) and isinstance(t, int) and 0 <= s < t <= len(text)):
            errs.append(f"{rid}: bad offsets {s}-{t} for {lab}")
            continue
        if text[s:t] != e.get("text"):
            errs.append(f"{rid}: span {s}-{t} is {text[s:t]!r}, gold text is {e.get('text')!r}")
        if text[s:t] != text[s:t].strip():
            errs.append(f"{rid}: span {s}-{t} has surrounding whitespace")
        spans.append((s, t))
    spans.sort()
    for (s1, t1), (s2, t2) in zip(spans, spans[1:]):
        if s2 < t1:
            errs.append(f"{rid}: overlapping gold spans {s1}-{t1} and {s2}-{t2}")
    for n in rec.get("negatives", []):
        s, t = n.get("start"), n.get("end")
        if not (isinstance(s, int) and isinstance(t, int) and 0 <= s < t <= len(text)):
            errs.append(f"{rid}: bad negative offsets {s}-{t}")
        elif text[s:t] != n.get("text"):
            errs.append(f"{rid}: negative {s}-{t} is {text[s:t]!r}, not {n.get('text')!r}")
    return errs


def fill_offsets(rec: dict) -> dict:
    """Add start/end to entities/negatives that only give "text" (and optional "occurrence", 1-based)."""
    text = rec["text"]
    for key in ("entities", "negatives"):
        for e in rec.get(key, []):
            if "start" in e and "end" in e:
                continue
            needle, nth = e["text"], e.get("occurrence", 1)
            pos = -1
            for _ in range(nth):
                pos = text.find(needle, pos + 1)
                if pos < 0:
                    raise ValueError(f"{rec.get('id')}: {needle!r} (occurrence {nth}) not in text")
            e["start"], e["end"] = pos, pos + len(needle)
            e.pop("occurrence", None)
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "fill"])
    ap.add_argument("path")
    args = ap.parse_args(argv)
    recs = load_jsonl(args.path)
    if args.command == "fill":
        recs = [fill_offsets(r) for r in recs]
        save_jsonl(recs, args.path)
    errs = [e for r in recs for e in validate_record(r)]
    ids = [r.get("id") for r in recs]
    if len(set(ids)) != len(ids):
        errs.append("duplicate ids")
    for e in errs:
        print(e)
    n_ent = sum(len(r.get("entities", [])) for r in recs)
    print(f"{len(recs)} records, {n_ent} gold entities, {len(errs)} problems")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
