"""Before/after table for one system from two ``run_eval`` output folders.

    python -m eval.compare eval/results/before_step6 eval/results --title "Synthetic, seed 20261208"

Reads ``metrics.csv`` and ``summary.csv`` from both folders (no raw values) and prints a markdown
table of per-entity typed precision / recall / F1, the micro averages and the share of hard
negatives with a false redaction, for ``--system`` (default ``Ours``).
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


def _metrics(folder: Path, system: str, view: str) -> dict[str, dict[str, str]]:
    with open(folder / "metrics.csv", newline="") as f:
        return {r["entity"]: r for r in csv.DictReader(f) if r["system"] == system and r["view"] == view}


def _summary(folder: Path, system: str) -> dict[str, str]:
    with open(folder / "summary.csv", newline="") as f:
        return next(r for r in csv.DictReader(f) if r["system"] == system)


def _fmt(value: str) -> str:
    return "–" if value in ("", "None") else f"{float(value):.3f}"


def _delta(before: str, after: str) -> str:
    if before in ("", "None") or after in ("", "None"):
        return ""
    d = float(after) - float(before)
    return f"{d:+.3f}" if abs(d) >= 0.0005 else "0"


def table(before: Path, after: Path, system: str = "Ours", view: str = "typed", title: str = "") -> str:
    b, a = _metrics(before, system, view), _metrics(after, system, view)
    sb, sa = _summary(before, system), _summary(after, system)
    lines = [f"### {title}" if title else "", ""]
    lines += [
        f"| Entity | Support | P before | P after | R before | R after | F1 before | F1 after | ΔF1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for entity, row in a.items():
        if entity == "MICRO":  # printed from summary.csv below
            continue
        old = b.get(entity, {})
        lines.append(
            f"| {entity} | {row['support']} | {_fmt(old.get('precision', ''))} | {_fmt(row['precision'])} | "
            f"{_fmt(old.get('recall', ''))} | {_fmt(row['recall'])} | {_fmt(old.get('f1', ''))} | "
            f"{_fmt(row['f1'])} | {_delta(old.get('f1', ''), row['f1'])} |"
        )
    p, r, f1 = (f"{view}_{k}" for k in ("precision", "recall", "f1"))
    lines.append(
        f"| **micro** | | {_fmt(sb[p])} | {_fmt(sa[p])} | {_fmt(sb[r])} | {_fmt(sa[r])} | "
        f"{_fmt(sb[f1])} | {_fmt(sa[f1])} | {_delta(sb[f1], sa[f1])} |"
    )
    hn_b, hn_a = (100 * float(s["hard_neg_false_redaction_rate"]) for s in (sb, sa))
    lines += [
        "",
        f"Hard-negative messages with a false redaction: {hn_b:.1f}% before, {hn_a:.1f}% after. "
        f"Hidden micro-F1: {_fmt(sb['hidden_f1'])} before, {_fmt(sa['hidden_f1'])} after. "
        f"Mean latency: {float(sb['latency_mean_ms']):.1f} ms before, {float(sa['latency_mean_ms']):.1f} ms after.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--system", default="Ours")
    ap.add_argument("--view", default="typed", choices=["typed", "hidden"])
    ap.add_argument("--title", default="")
    args = ap.parse_args()
    print(table(args.before, args.after, args.system, args.view, args.title))


if __name__ == "__main__":
    main()
