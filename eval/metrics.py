"""Span-level scoring for PII redaction.

Two views of correctness, both per entity type and micro-averaged:

* **Hidden**: did the value disappear? A gold span counts as found when every letter and digit in
  it lies inside some predicted span, whatever that span's label. A predicted span counts as
  correct when it overlaps any gold span.
* **Typed**: was it also called the right thing? The same tests, restricted to predicted spans
  whose label equals the gold label.

Recall is computed over gold spans, precision over predicted spans:

    R(T) = gold spans of type T that are found      / gold spans of type T
    P(T) = predicted spans labelled T that are correct / predicted spans labelled T

In the hidden view labels are ignored, so a prediction that overlaps gold is counted under the
gold span's type (the one it overlaps most): a UPI_ID-labelled span over an e-mail is a correct
EMAIL_ADDRESS prediction there. A false alarm has no gold type and is counted under its own label. Partly covered gold spans (only some
digits of a phone number hidden) are misses in both views: the rest of the value still leaks.

F1 is the harmonic mean of P and R; when a type has gold spans but no predictions, P is undefined
and F1 is 0. Values that cannot be computed are None.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

Span = tuple[int, int, str]  # (start, end, label), end exclusive


@dataclass
class Counts:
    n_gold: int = 0
    tp_gold: int = 0
    n_pred: int = 0
    tp_pred: int = 0

    def add(self, other: "Counts") -> None:
        self.n_gold += other.n_gold
        self.tp_gold += other.tp_gold
        self.n_pred += other.n_pred
        self.tp_pred += other.tp_pred

    @property
    def precision(self) -> Optional[float]:
        return self.tp_pred / self.n_pred if self.n_pred else None

    @property
    def recall(self) -> Optional[float]:
        return self.tp_gold / self.n_gold if self.n_gold else None

    @property
    def f1(self) -> Optional[float]:
        if not self.n_gold and not self.n_pred:
            return None
        p, r = self.precision or 0.0, self.recall or 0.0
        if not self.n_gold:  # predictions of a type with no gold: F1 is not meaningful
            return None
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass
class MessageResult:
    """Per-gold and per-prediction outcomes for one message (used for error analysis)."""

    gold_hidden: list[bool] = field(default_factory=list)
    gold_typed: list[bool] = field(default_factory=list)
    gold_coverage: list[float] = field(default_factory=list)  # share of alnum chars hidden
    gold_pred_labels: list[list[str]] = field(default_factory=list)  # labels of overlapping preds
    pred_hidden: list[bool] = field(default_factory=list)
    pred_gold_label: list[Optional[str]] = field(default_factory=list)  # type of the most-overlapped gold
    pred_typed: list[bool] = field(default_factory=list)


def _alnum_positions(text: str, start: int, end: int) -> list[int]:
    pos = [i for i in range(start, end) if text[i].isalnum()]
    return pos or list(range(start, end))


def _covered(positions: Iterable[int], preds: Sequence[Span]) -> int:
    return sum(1 for i in positions if any(s <= i < e for s, e, _ in preds))


def _overlaps(a: Span, b: Span) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def score_message(text: str, gold: Sequence[Span], preds: Sequence[Span]) -> MessageResult:
    res = MessageResult()
    for g in gold:
        pos = _alnum_positions(text, g[0], g[1])
        n_any = _covered(pos, preds)
        n_typed = _covered(pos, [p for p in preds if p[2] == g[2]])
        res.gold_hidden.append(n_any == len(pos))
        res.gold_typed.append(n_typed == len(pos))
        res.gold_coverage.append(n_any / len(pos))
        res.gold_pred_labels.append(sorted({p[2] for p in preds if _overlaps(p, g)}))
    for p in preds:
        hits = [(min(p[1], g[1]) - max(p[0], g[0]), g[2]) for g in gold if _overlaps(p, g)]
        res.pred_hidden.append(bool(hits))
        res.pred_gold_label.append(max(hits)[1] if hits else None)
        res.pred_typed.append(any(_overlaps(p, g) and p[2] == g[2] for g in gold))
    return res


@dataclass
class Report:
    hidden: dict[str, Counts]
    typed: dict[str, Counts]
    hidden_micro: Counts
    typed_micro: Counts
    hard_negative_messages: int
    hard_negative_with_false_redaction: int

    @property
    def hard_negative_fp_rate(self) -> Optional[float]:
        if not self.hard_negative_messages:
            return None
        return self.hard_negative_with_false_redaction / self.hard_negative_messages

    def macro_f1(self, view: str, labels: Iterable[str]) -> Optional[float]:
        table = self.hidden if view == "hidden" else self.typed
        vals = [table[lab].f1 for lab in labels if lab in table and table[lab].f1 is not None]
        return sum(vals) / len(vals) if vals else None


def evaluate(records: Sequence[dict], predictions: Sequence[Sequence[Span]]) -> tuple[Report, list[MessageResult]]:
    """records: gold records (see eval/gold.py); predictions: spans per record, same order."""
    if len(records) != len(predictions):
        raise ValueError("one prediction list per record is required")
    hidden: dict[str, Counts] = defaultdict(Counts)
    typed: dict[str, Counts] = defaultdict(Counts)
    per_msg: list[MessageResult] = []
    hn_total = hn_bad = 0
    for rec, preds in zip(records, predictions):
        gold = [(e["start"], e["end"], e["label"]) for e in rec["entities"]]
        m = score_message(rec["text"], gold, preds)
        per_msg.append(m)
        for g, ok_h, ok_t in zip(gold, m.gold_hidden, m.gold_typed):
            hidden[g[2]].n_gold += 1
            hidden[g[2]].tp_gold += ok_h
            typed[g[2]].n_gold += 1
            typed[g[2]].tp_gold += ok_t
        for p, ok_h, ok_t, glab in zip(preds, m.pred_hidden, m.pred_typed, m.pred_gold_label):
            hidden[glab or p[2]].n_pred += 1
            hidden[glab or p[2]].tp_pred += ok_h
            typed[p[2]].n_pred += 1
            typed[p[2]].tp_pred += ok_t
        if rec.get("kind") == "hard_negative":
            hn_total += 1
            hn_bad += not all(m.pred_hidden)
    hidden_micro, typed_micro = Counts(), Counts()
    for c in hidden.values():
        hidden_micro.add(c)
    for c in typed.values():
        typed_micro.add(c)
    return Report(dict(hidden), dict(typed), hidden_micro, typed_micro, hn_total, hn_bad), per_msg


def confusion(records: Sequence[dict], per_msg: Sequence[MessageResult]) -> Counter:
    """(gold label, outcome) counts; outcome is 'ok', 'missed', 'partial' or 'as <LABEL>'."""
    out: Counter = Counter()
    for rec, m in zip(records, per_msg):
        for e, h, t, cov, labs in zip(rec["entities"], m.gold_hidden, m.gold_typed, m.gold_coverage, m.gold_pred_labels):
            if t:
                out[(e["label"], "ok")] += 1
            elif h:
                out[(e["label"], "as " + "+".join(x for x in labs if x != e["label"]))] += 1
            elif cov > 0:
                out[(e["label"], "partial")] += 1
            else:
                out[(e["label"], "missed")] += 1
    return out
