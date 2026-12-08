"""Turn inline-marked messages into the gold JSONL format (see eval/gold.py).

    python -m eval.markup_to_jsonl eval/handwritten.txt                 # -> eval/handwritten.jsonl
    python -m eval.markup_to_jsonl in.txt -o out.jsonl --prefix hw --lang en

Input: one message per line. Mark each PII value inline as [[LABEL:value]]:

    mera PAN [[IN_PAN:ABCPK1234F]] hai, call [[PERSON:Ritu]] on [[IN_PHONE:98450 12345]]

Everything outside [[...]] is non-PII. Rules:
- Labels must be in REDACT_ENTITIES and scored by the eval (eval.gold.LABELS).
- The value is everything after the first ':'; no spaces at either end, no '[[' or ']]' inside.
- A literal backslash-n (two characters, \\n) inside a line becomes a newline, for multi-line
  messages such as pasted forms or a number split over two lines.
- Blank lines are skipped. Lines whose first non-space character is '#' are comments.
  A comment of the form '# lang: hinglish' sets "lang" (en, hinglish, kn, hi) for the lines
  after it; before any such line, --lang applies.

Output records: id (prefix-NNNN, in file order), kind ("hard_negative" if the message has no
entity other than EMAIL_ADDRESS, else "positive"), lang, text, entities with exact start/end,
and src_line (the input line number). Problems are reported as line:column with the label but
never the value; if there is any problem, nothing is written and the exit code is 1.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from desiredact.core import REDACT_ENTITIES
from eval.gold import LABELS, save_jsonl, validate_record

LANGS = ("en", "hinglish", "kn", "hi")
OPEN, CLOSE = "[[", "]]"
LANG_DIRECTIVE = re.compile(r"#\s*lang\s*:\s*(\S+)\s*$", re.IGNORECASE)
LABEL_SHAPE = re.compile(r"[A-Z][A-Z_]*|[a-z]+(?:_[a-z]+)+")
NON_PII_FOR_KIND = {"EMAIL_ADDRESS"}  # hard negatives may still contain e-mail addresses


class MarkupError(ValueError):
    pass


def _check_label(label: str, col: int) -> None:
    if label not in REDACT_ENTITIES:
        # Echo the label only if it looks like one: a swapped [[value:LABEL]] must not print the value.
        shown = repr(label) if LABEL_SHAPE.fullmatch(label) else "(not shown: does not look like a label)"
        hint = f" (did you mean {label.upper()}?)" if label.upper() in REDACT_ENTITIES else ""
        raise MarkupError(f"col {col}: unknown label {shown}{hint}; "
                          f"allowed: {' '.join(l for l in REDACT_ENTITIES if l in LABELS)}")
    if label not in LABELS:
        raise MarkupError(f"col {col}: {label} is redacted but not scored by the eval "
                          f"(not in eval.gold.LABELS), so eval.gold check would reject it")


def parse_line(line: str) -> tuple[str, list[dict]]:
    """Parse one marked-up message. Returns (text, entities) or raises MarkupError.

    Columns in error messages are 1-based positions in `line` as given.
    """
    text_parts: list[str] = []
    entities: list[dict] = []
    out_len = 0
    i = 0
    while True:
        o = line.find(OPEN, i)
        c = line.find(CLOSE, i)
        if c != -1 and (o == -1 or c < o):
            raise MarkupError(f"col {c + 1}: ']]' without a matching '[['")
        if o == -1:
            break
        lit = line[i:o].replace("\\n", "\n")
        text_parts.append(lit)
        out_len += len(lit)
        end = line.find(CLOSE, o + 2)
        if end == -1:
            raise MarkupError(f"col {o + 1}: '[[' without a closing ']]'")
        inner = line[o + 2:end]
        if OPEN in inner:
            raise MarkupError(f"col {o + 2 + inner.index(OPEN) + 1}: '[[' inside another [[...]]")
        if ":" not in inner:
            raise MarkupError(f"col {o + 1}: missing ':' in [[LABEL:value]]")
        label, value = inner.split(":", 1)
        label = label.strip()
        _check_label(label, o + 3)
        value = value.replace("\\n", "\n")
        if not value.strip():
            raise MarkupError(f"col {o + 1}: empty {label} value")
        if value != value.strip():
            raise MarkupError(f"col {o + 1}: {label} value has spaces at its start or end; "
                              f"put them outside the [[...]]")
        entities.append({"label": label, "text": value, "start": out_len, "end": out_len + len(value)})
        text_parts.append(value)
        out_len += len(value)
        i = end + 2
    lit = line[i:].replace("\\n", "\n")
    text_parts.append(lit)
    text = "".join(text_parts)
    # A line made only of "\n" escapes is blank once they are expanded.
    if not text.strip():
        raise MarkupError("col 1: message is empty")
    return text, entities


def convert(lines: list[str], prefix: str = "hw", lang: str = "en") -> tuple[list[dict], list[str]]:
    """Convert input lines. Returns (records, problems); problems are 'line N, col M: ...'."""
    if lang not in LANGS:
        raise ValueError(f"lang must be one of {LANGS}")
    records: list[dict] = []
    problems: list[str] = []
    for lineno, raw in enumerate(lines, start=1):
        line = raw.rstrip("\r\n").strip()
        if not line:
            continue
        if line.startswith("#"):
            m = LANG_DIRECTIVE.match(line)
            if m:
                if m.group(1).lower() in LANGS:
                    lang = m.group(1).lower()
                else:
                    problems.append(f"line {lineno}: unknown lang {m.group(1)!r}; allowed: {' '.join(LANGS)}")
            continue
        try:
            text, entities = parse_line(line)
        except MarkupError as e:
            problems.append(f"line {lineno}, {e}")
            continue
        has_pii = any(e["label"] not in NON_PII_FOR_KIND for e in entities)
        rec = {
            "id": f"{prefix}-{len(records) + 1:04d}",
            "kind": "positive" if has_pii else "hard_negative",
            "lang": lang,
            "text": text,
            "entities": entities,
            "src_line": lineno,
        }
        # validate_record messages quote span text; report only that the line failed and why.
        for err in validate_record(rec):
            problems.append(f"line {lineno}: gold check failed: {_redact_gold_error(err)}")
        records.append(rec)
    return records, problems


def _redact_gold_error(err: str) -> str:
    """Drop quoted values from an eval.gold message so no PII is printed."""
    return re.sub(r"'[^']*'|\"[^\"]*\"", "<…>", err.split(": ", 1)[-1])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path, help="marked-up text file, one message per line")
    ap.add_argument("-o", "--out", type=Path, default=None, help="output JSONL (default: input with .jsonl)")
    ap.add_argument("--prefix", default="hw", help="id prefix (default: hw)")
    ap.add_argument("--lang", default="en", choices=LANGS, help="lang before any '# lang:' line")
    args = ap.parse_args(argv)

    out = args.out or args.input.with_suffix(".jsonl")
    if out.resolve() == args.input.resolve():
        ap.error("output would overwrite the input")
    with open(args.input, encoding="utf-8") as f:
        lines = f.readlines()
    records, problems = convert(lines, prefix=args.prefix, lang=args.lang)
    for p in problems:
        print(p, file=sys.stderr)
    if problems:
        print(f"{len(problems)} problem(s); nothing written", file=sys.stderr)
        return 1
    save_jsonl(records, out)
    n_ent = sum(len(r["entities"]) for r in records)
    n_neg = sum(r["kind"] == "hard_negative" for r in records)
    print(f"wrote {out}: {len(records)} messages ({n_neg} hard negatives), {n_ent} gold entities")
    return 0


if __name__ == "__main__":
    sys.exit(main())
