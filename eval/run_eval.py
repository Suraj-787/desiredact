"""Compare Presidio baselines with DesiRedact on a gold-labelled JSONL set.

    python -m eval.run_eval                                  # synthetic set -> eval/results/
    python -m eval.run_eval --data eval/handwritten.jsonl --out eval/results/handwritten

Systems (all at score threshold 0.5, the threshold DesiRedact uses):
    B0    Presidio AnalyzerEngine with its default recognizers (Indian ones ship disabled)
    B1    B0 + Presidio's six Indian recognizers (Aadhaar, PAN, vehicle, voter, passport, GSTIN)
    Ours  DesiRedact (desiredact.core.analyze), context boost 0.4
Extra runs, reported in the summary only:
    Ours@0.35   context-boost ablation (Presidio's default factor)
    B0@0        Presidio's literal default threshold (0.0)

Label space: baseline labels are mapped to ours where they mean the same thing (PHONE_NUMBER ->
IN_PHONE, US_BANK_NUMBER -> BANK_ACCOUNT, US_DRIVER_LICENSE -> IN_DL, US_PASSPORT -> IN_PASSPORT).
DATE_TIME, LOCATION, NRP, URL and ORGANIZATION are dropped from every system before scoring:
they describe context, not a person, and are not in the gold label set. How often B0 would have
redacted hard negatives with them kept is reported separately. Every other label (US_SSN,
UK_NHS, CREDIT_CARD, ...) is kept: those spans would be redacted, so they count.

Outputs (in --out): metrics.csv, summary.csv, results.md, typed_f1_by_entity.png,
hidden_recall_by_entity.png, raw_predictions.jsonl (git-ignored: holds synthetic values).
Logs and results.md never print raw values: examples are shape-masked (ABCPK1234F -> XXXXX9999X).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import statistics
import time
import uuid
import warnings
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Callable

from eval.gold import LABELS, load_jsonl, validate_record
from eval.metrics import Counts, Report, confusion, evaluate

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "eval" / "data" / "synthetic.jsonl"
DEFAULT_OUT = ROOT / "eval" / "results"
THRESHOLD = 0.5

LABEL_MAP = {
    "PHONE_NUMBER": "IN_PHONE",
    "US_BANK_NUMBER": "BANK_ACCOUNT",
    "US_DRIVER_LICENSE": "IN_DL",
    "US_PASSPORT": "IN_PASSPORT",
}
CONTEXT_LABELS = {"DATE_TIME", "LOCATION", "NRP", "URL", "ORGANIZATION"}
MAIN_SYSTEMS = ("B0", "B1", "Ours")
SYSTEM_DESC = {
    "B0": "Presidio defaults",
    "B1": "Presidio + 6 Indian recognizers",
    "Ours": "DesiRedact (boost 0.4)",
    "Ours@0.35": "DesiRedact, boost 0.35",
    "B0@0": "Presidio defaults, threshold 0",
}
COLORS = {"B0": "#257de0", "B1": "#f47230", "Ours": "#00b894"}  # dataviz reference slots 1-3

Span = tuple[int, int, str]


# ---------------------------------------------------------------------------------------------
# Systems
# ---------------------------------------------------------------------------------------------


def build_systems() -> dict[str, Callable[[str], list[Span]]]:
    """Name -> fn(text) -> spans in the gold label space (context labels not yet dropped)."""
    from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_analyzer.predefined_recognizers import (
        InAadhaarRecognizer, InGstinRecognizer, InPanRecognizer, InPassportRecognizer,
        InVehicleRegistrationRecognizer, InVoterRecognizer,
    )

    from desiredact.core import analyze

    nlp = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
    }).create_engine()
    b0 = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
    reg = RecognizerRegistry(supported_languages=["en"])
    reg.load_predefined_recognizers(languages=["en"], nlp_engine=nlp)
    for cls in (InAadhaarRecognizer, InPanRecognizer, InVehicleRegistrationRecognizer,
                InVoterRecognizer, InPassportRecognizer, InGstinRecognizer):
        reg.add_recognizer(cls())
    b1 = AnalyzerEngine(nlp_engine=nlp, registry=reg, supported_languages=["en"])

    def presidio(engine, threshold):
        def run(text: str) -> list[Span]:
            res = engine.analyze(text=text, language="en", score_threshold=threshold)
            return [(r.start, r.end, LABEL_MAP.get(r.entity_type, r.entity_type)) for r in res]
        return run

    def ours(boost):
        def run(text: str) -> list[Span]:
            return [(r.start, r.end, r.entity_type) for r in analyze(text, context_boost=boost)]
        return run

    return {
        "B0": presidio(b0, THRESHOLD),
        "B1": presidio(b1, THRESHOLD),
        "Ours": ours(0.4),
        "Ours@0.35": ours(0.35),
        "B0@0": presidio(b0, 0.0),
    }


def drop_context(spans: list[Span]) -> list[Span]:
    return [s for s in spans if s[2] not in CONTEXT_LABELS]


def run_systems(records: list[dict], systems: dict) -> tuple[dict[str, list[list[Span]]], dict[str, list[float]]]:
    preds: dict[str, list[list[Span]]] = {}
    times: dict[str, list[float]] = {}
    for name, fn in systems.items():
        for r in records[:5]:  # warm-up (lazy model loads, caches)
            fn(r["text"])
        out, ms = [], []
        for r in records:
            t0 = time.perf_counter()
            spans = fn(r["text"])
            ms.append((time.perf_counter() - t0) * 1000)
            out.append(sorted(set(spans)))
        preds[name], times[name] = out, ms
        print(f"  {name:<10} {statistics.mean(ms):6.1f} ms/message")
    return preds, times


def redact_latency(records: list[dict]) -> list[float]:
    """End-to-end time DesiRedact adds to one request: redact the prompt, restore the reply
    (here the redacted prompt stands in for the reply). Fresh session per message."""
    from desiredact.core.redact import redact
    from desiredact.core.restore import restore
    from desiredact.core.vault import VaultStore

    store = VaultStore()
    for r in records[:5]:
        redact(r["text"], "warmup", store=store)
    ms = []
    for r in records:
        sid = uuid.uuid4().hex
        t0 = time.perf_counter()
        clean, _ = redact(r["text"], sid, store=store)
        restore(clean, sid, store=store)
        ms.append((time.perf_counter() - t0) * 1000)
    return ms


# ---------------------------------------------------------------------------------------------
# Reporting helpers
# ---------------------------------------------------------------------------------------------


def shape(s: str) -> str:
    """Mask a value but keep its format: letters -> X/x, digits -> 9, any non-ASCII char -> *."""
    out = []
    for ch in s:
        if ch.isdigit() and ch.isascii():
            out.append("9")
        elif ch.isascii() and ch.isalpha():
            out.append("X" if ch.isupper() else "x")
        elif not ch.isascii() and not ch.isspace():
            out.append("*")
        else:
            out.append(ch)
    return "".join(out)


def masked_snippet(rec: dict, start: int, end: int, mask_focus: bool = True, width: int = 30) -> str:
    """Context around [start, end) with every gold span shape-masked; the focus span is wrapped
    in ⟦ ⟧ and masked too unless mask_focus is False (false positives: not PII by definition)."""
    text = rec["text"]
    lo, hi = max(0, start - width), min(len(text), end + width)
    mask = [(e["start"], e["end"]) for e in rec["entities"]] + ([(start, end)] if mask_focus else [])
    chars = list(text)
    for s, e in mask:
        for i in range(s, e):
            chars[i] = shape(text[i])
    chars.insert(end, "⟧")
    chars.insert(start, "⟦")
    snip = "".join(chars[lo:hi + 2]).replace("\n", " / ")
    return ("…" if lo > 0 else "") + snip + ("…" if hi < len(text) else "")


def fmt(x) -> str:
    return "–" if x is None else f"{x:.3f}"


def pct(x) -> str:
    return "–" if x is None else f"{100 * x:.1f}%"


def report_rows(name: str, rep: Report) -> list[dict]:
    rows = []
    for view, table, micro in (("hidden", rep.hidden, rep.hidden_micro), ("typed", rep.typed, rep.typed_micro)):
        others = sorted(set(table) - set(LABELS))
        for lab in list(LABELS) + others + ["MICRO"]:
            c = micro if lab == "MICRO" else table.get(lab, Counts())
            rows.append({"system": name, "view": view, "entity": lab, "support": c.n_gold, "n_pred": c.n_pred,
                         "tp_gold": c.tp_gold, "tp_pred": c.tp_pred, "precision": c.precision,
                         "recall": c.recall, "f1": c.f1})
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})


def charts(out: Path, reports: dict[str, Report]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def grouped(metric: Callable[[Report, str], float | None], title: str, xlabel: str, fname: str) -> None:
        labels = list(LABELS)[::-1]  # first label on top
        n_sys = len(MAIN_SYSTEMS)
        bar, gap = 0.24, 0.02
        fig, ax = plt.subplots(figsize=(8, 7.5), dpi=150)
        for k, name in enumerate(MAIN_SYSTEMS):
            ys = [i + (n_sys - 1 - k - (n_sys - 1) / 2) * (bar + gap) for i in range(len(labels))]
            vals = [metric(reports[name], lab) or 0.0 for lab in labels]
            ax.barh(ys, vals, height=bar, color=COLORS[name], label=f"{name}: {SYSTEM_DESC[name]}", zorder=2)
        ax.set_yticks(range(len(labels)), labels, fontsize=9, color="#191919")
        ax.set_xlim(0, 1)
        ax.set_xlabel(xlabel, fontsize=9, color="#666666")
        ax.xaxis.grid(True, color="#e6e6e6", linewidth=0.8, zorder=0)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#cccccc")
        ax.tick_params(axis="both", colors="#666666", length=0)
        ax.set_title(title, loc="left", fontsize=11, color="#191919", pad=28)
        ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, frameon=False, fontsize=8,
                  handlelength=1, handleheight=1)
        fig.tight_layout()
        fig.savefig(out / fname, facecolor="white")
        plt.close(fig)

    grouped(lambda rep, lab: rep.typed.get(lab, Counts()).f1, "Typed F1 by entity (label must match)",
            "F1 (0 where a system never finds the type)", "typed_f1_by_entity.png")
    grouped(lambda rep, lab: rep.hidden.get(lab, Counts()).recall, "Share of gold values fully hidden, by entity",
            "Hidden recall (any label)", "hidden_recall_by_entity.png")


# ---------------------------------------------------------------------------------------------
# Error analysis
# ---------------------------------------------------------------------------------------------


def miss_groups(records: list[dict], preds: list[list[Span]], per_msg) -> list[tuple[tuple, list[str]]]:
    """Group Ours' gold misses (typed) by (label, outcome, format); masked examples per group."""
    groups: dict[tuple, list[str]] = defaultdict(list)
    for rec, p, m in zip(records, preds, per_msg):
        for e, h, t, cov, labs in zip(rec["entities"], m.gold_hidden, m.gold_typed, m.gold_coverage, m.gold_pred_labels):
            if t:
                continue
            if h:
                outcome = "hidden, typed " + "+".join(x for x in labs if x != e["label"])
            elif cov > 0:
                outcome = "partly hidden"
            else:
                outcome = "not detected"
            fmt_tag = e.get("fmt", "").split("/")[0]
            groups[(e["label"], outcome, fmt_tag)].append(masked_snippet(rec, e["start"], e["end"]))
    return sorted(groups.items(), key=lambda kv: -len(kv[1]))


def false_positive_groups(records: list[dict], preds: list[list[Span]], per_msg) -> list[tuple[tuple, list[str]]]:
    groups: dict[tuple, list[str]] = defaultdict(list)
    for rec, p, m in zip(records, preds, per_msg):
        for span, ok in zip(p, m.pred_hidden):
            if ok:
                continue
            kinds = [n["type"] for n in rec.get("negatives", []) if n["start"] < span[1] and span[0] < n["end"]]
            what = kinds[0] if kinds else "other text"
            groups[(span[2], what)].append(masked_snippet(rec, span[0], span[1], mask_focus=False))
    return sorted(groups.items(), key=lambda kv: -len(kv[1]))


def breakdown(records: list[dict], per_msg, key: Callable[[dict, dict], str | None]) -> dict[str, tuple[int, int]]:
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for rec, m in zip(records, per_msg):
        for e, h in zip(rec["entities"], m.gold_hidden):
            k = key(rec, e)
            if k is None:
                continue
            out[k][0] += h
            out[k][1] += 1
    return {k: (v[0], v[1]) for k, v in sorted(out.items())}


# ---------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Evaluate B0 / B1 / Ours on a gold JSONL set.")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--limit", type=int, default=None, help="only the first N records (smoke runs)")
    args = ap.parse_args(argv)

    warnings.filterwarnings("ignore")
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    records = load_jsonl(args.data)[: args.limit]
    problems = [p for r in records for p in validate_record(r)]
    if problems:
        raise SystemExit("gold file has problems:\n" + "\n".join(problems[:20]))
    args.out.mkdir(parents=True, exist_ok=True)
    print(f"{len(records)} records from {args.data}")

    print("loading systems ...")
    systems = build_systems()
    print("running:")
    raw, times = run_systems(records, systems)
    e2e = redact_latency(records)
    print(f"  redact+restore (Ours, end to end) {statistics.mean(e2e):.1f} ms/message")

    preds = {name: [drop_context(p) for p in ps] for name, ps in raw.items()}
    results = {name: evaluate(records, ps) for name, ps in preds.items()}
    reports = {name: rp for name, (rp, _) in results.items()}

    # raw predictions (git-ignored)
    with open(args.out / "raw_predictions.jsonl", "w", encoding="utf-8") as f:
        for i, rec in enumerate(records):
            f.write(json.dumps({"id": rec["id"], **{n: raw[n][i] for n in raw}}, ensure_ascii=False) + "\n")

    rows = [row for name in ("B0", "B1", "Ours", "Ours@0.35") for row in report_rows(name, reports[name])]
    write_csv(args.out / "metrics.csv", rows)

    def lat(ms):
        q = statistics.quantiles(ms, n=20)
        return statistics.mean(ms), statistics.median(ms), q[18]

    # B0 with context labels kept: how often it would redact hard negatives as deployed.
    b0_ctx_rep, _ = evaluate(records, raw["B0"])
    summary = []
    for name in SYSTEM_DESC:
        rp = reports[name]
        m, p50, p95 = lat(times[name])
        summary.append({
            "system": name, "description": SYSTEM_DESC[name],
            "hidden_precision": rp.hidden_micro.precision, "hidden_recall": rp.hidden_micro.recall,
            "hidden_f1": rp.hidden_micro.f1, "typed_precision": rp.typed_micro.precision,
            "typed_recall": rp.typed_micro.recall, "typed_f1": rp.typed_micro.f1,
            "typed_macro_f1": rp.macro_f1("typed", LABELS),
            "hard_neg_false_redaction_rate": rp.hard_negative_fp_rate,
            "latency_mean_ms": m, "latency_p50_ms": p50, "latency_p95_ms": p95,
        })
    write_csv(args.out / "summary.csv", summary)
    charts(args.out, reports)

    # ------------------------------------------------------------------ markdown
    n_hn = reports["Ours"].hard_negative_messages
    md = [f"# Evaluation results: {args.data.name}", "",
          f"Generated by `eval/run_eval.py` on {date.today().isoformat()}. {len(records)} messages "
          f"({n_hn} hard negatives), {sum(len(r['entities']) for r in records)} gold entities. "
          f"Score threshold {THRESHOLD} for every system unless noted. Context labels "
          f"({', '.join(sorted(CONTEXT_LABELS))}) are dropped before scoring; see the docstring of "
          "`eval/run_eval.py` for the label mapping.", "",
          "**Hidden** = every letter/digit of the gold value lies inside some redaction, any label. "
          "**Typed** = the same, with the right label. Precision is over predicted spans; a partly "
          "hidden value is a miss.", "",
          "## Summary (micro-averaged)", "",
          "| System | Hidden P | Hidden R | Hidden F1 | Typed P | Typed R | Typed F1 | Typed macro-F1 | Hard negatives with a false redaction | ms/message (mean / p95) |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in summary:
        md.append(f"| {s['system']}: {s['description']} | {fmt(s['hidden_precision'])} | {fmt(s['hidden_recall'])} | "
                  f"{fmt(s['hidden_f1'])} | {fmt(s['typed_precision'])} | {fmt(s['typed_recall'])} | "
                  f"{fmt(s['typed_f1'])} | {fmt(s['typed_macro_f1'])} | {pct(s['hard_neg_false_redaction_rate'])} | "
                  f"{s['latency_mean_ms']:.1f} / {s['latency_p95_ms']:.1f} |")
    em, e50, e95 = lat(e2e)
    md += ["", f"With DATE_TIME/LOCATION/NRP/URL/ORGANIZATION kept, B0 falsely redacts something in "
           f"{pct(b0_ctx_rep.hard_negative_fp_rate)} of hard-negative messages "
           f"(hidden precision {fmt(b0_ctx_rep.hidden_micro.precision)}).", "",
           f"**Latency added per request by DesiRedact** (redact prompt + restore reply, fresh session, "
           f"CPU, after warm-up): mean {em:.1f} ms, median {e50:.1f} ms, p95 {e95:.1f} ms.", ""]

    for view in ("typed", "hidden"):
        md += [f"## Per entity: {view}", "",
               "| Entity | Support | " + " | ".join(f"{n} P | {n} R | {n} F1" for n in MAIN_SYSTEMS) + " |",
               "|---|---:|" + "---:|" * (3 * len(MAIN_SYSTEMS))]
        for lab in LABELS:
            cells = []
            for n in MAIN_SYSTEMS:
                c = getattr(reports[n], view).get(lab, Counts())
                cells += [fmt(c.precision), fmt(c.recall), fmt(c.f1)]
            md.append(f"| {lab} | {reports['Ours'].typed.get(lab, Counts()).n_gold} | " + " | ".join(cells) + " |")
        others = sorted({lab for n in MAIN_SYSTEMS for lab in getattr(reports[n], view)} - set(LABELS))
        if others and view == "typed":
            md += ["", "Predictions with labels outside the gold set (all false alarms in the typed view): " +
                   "; ".join(f"{n}: " + ", ".join(f"{lab} {reports[n].typed[lab].n_pred}" for lab in others
                                                  if lab in reports[n].typed) for n in MAIN_SYSTEMS)]
        md.append("")

    # ablation
    a, b = reports["Ours@0.35"], reports["Ours"]
    md += ["## Context-boost ablation (Ours, 0.35 vs 0.4)", "",
           "| Entity | Typed P 0.35 | Typed R 0.35 | Typed F1 0.35 | Typed P 0.4 | Typed R 0.4 | Typed F1 0.4 | ΔF1 |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    changed = False
    for lab in LABELS + ("MICRO",):
        ca = a.typed_micro if lab == "MICRO" else a.typed.get(lab, Counts())
        cb = b.typed_micro if lab == "MICRO" else b.typed.get(lab, Counts())
        if lab != "MICRO" and (ca.tp_gold, ca.n_pred, ca.tp_pred) == (cb.tp_gold, cb.n_pred, cb.tp_pred):
            continue
        changed |= lab != "MICRO"
        d = None if ca.f1 is None or cb.f1 is None else cb.f1 - ca.f1
        md.append(f"| {lab} | {fmt(ca.precision)} | {fmt(ca.recall)} | {fmt(ca.f1)} | {fmt(cb.precision)} | "
                  f"{fmt(cb.recall)} | {fmt(cb.f1)} | {'–' if d is None else f'{d:+.3f}'} |")
    if not changed:
        md.append("\nNo entity changes between the two settings; only the micro row is shown.")
    md += ["", f"Hard negatives with a false redaction: {pct(a.hard_negative_fp_rate)} at 0.35, "
           f"{pct(b.hard_negative_fp_rate)} at 0.4.", ""]

    # confusion + breakdowns for Ours
    _, ours_msgs = results["Ours"]
    conf = confusion(records, ours_msgs)
    md += ["## Ours: outcome per gold entity", "",
           "| Entity | ok | hidden, other label | partly hidden | not detected |", "|---|---:|---:|---:|---:|"]
    for lab in LABELS:
        as_other = sum(v for (l, o), v in conf.items() if l == lab and o.startswith("as "))
        md.append(f"| {lab} | {conf[(lab, 'ok')]} | {as_other} | {conf[(lab, 'partial')]} | {conf[(lab, 'missed')]} |")
    mislabels = Counter({(l, o[3:]): v for (l, o), v in conf.items() if o.startswith("as ")})
    if mislabels:
        md += ["", "Label confusions (gold → predicted): " +
               ", ".join(f"{g} → {p} ({v})" for (g, p), v in mislabels.most_common())]
    md.append("")

    md += ["## Hidden recall by language and name source", "",
           "| Group | " + " | ".join(MAIN_SYSTEMS) + " |", "|---|" + "---:|" * len(MAIN_SYSTEMS)]
    for title, key in (("lang", lambda r, e: r.get("lang")),
                       ("PERSON source", lambda r, e: e.get("src") if e["label"] == "PERSON" else None),
                       ("PERSON form", lambda r, e: e.get("fmt") if e["label"] == "PERSON" else None),
                       ("IN_PHONE format", lambda r, e: (e.get("fmt") or "").split("_")[0] or None if e["label"] == "IN_PHONE" else None)):
        bds = {n: breakdown(records, results[n][1], key) for n in MAIN_SYSTEMS}
        for k in bds["Ours"]:
            md.append(f"| {title}={k} (n={bds['Ours'][k][1]}) | " +
                      " | ".join(pct(bds[n][k][0] / bds[n][k][1]) for n in MAIN_SYSTEMS) + " |")
    md.append("")

    md += ["## Ours: most common misses (typed)", "",
           "Values are shape-masked (letters → X/x, digits → 9, Indic script → *); ⟦ ⟧ marks the gold span.", ""]
    for (lab, outcome, fmt_tag), ex in miss_groups(records, preds["Ours"], ours_msgs)[:10]:
        md.append(f"- **{lab}**, {outcome}, format `{fmt_tag or '-'}`: {len(ex)}")
        for s in ex[:2]:
            md.append(f"  - `{s}`")
    md += ["", "## Ours: false redactions", "",
           "⟦ ⟧ marks the predicted span, shown as is (it overlaps no gold PII); gold values around it stay masked.", ""]
    fp_groups = false_positive_groups(records, preds["Ours"], ours_msgs)
    for (lab, what), ex in fp_groups[:10]:
        md.append(f"- **{lab}** on {what}: {len(ex)}")
        for s in ex[:3]:
            md.append(f"  - `{s}`")
    fp_words = Counter(rec["text"][a:b].lower() for rec, p, m in zip(records, preds["Ours"], ours_msgs)
                       for (a, b, _), ok in zip(p, m.pred_hidden) if not ok)
    md += ["", "Most frequent falsely redacted strings: " +
           ", ".join(f"`{w}` ({c})" for w, c in fp_words.most_common(20))]
    md += ["", "## Charts", "", "![typed F1](typed_f1_by_entity.png)", "",
           "![hidden recall](hidden_recall_by_entity.png)", ""]

    (args.out / "results.md").write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {args.out}/results.md, metrics.csv, summary.csv, charts")
    for s in summary:
        print(f"  {s['system']:<10} hidden F1 {fmt(s['hidden_f1'])}  typed F1 {fmt(s['typed_f1'])}  "
              f"HN false-redaction {pct(s['hard_neg_false_redaction_rate'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
