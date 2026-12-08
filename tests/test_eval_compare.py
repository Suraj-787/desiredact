"""eval/compare.py: before/after table from two run_eval folders (made-up numbers)."""

import csv

from eval.compare import table

FIELDS_M = ["system", "view", "entity", "support", "n_pred", "tp_gold", "tp_pred", "precision", "recall", "f1"]
FIELDS_S = ["system", "description", "hidden_precision", "hidden_recall", "hidden_f1", "typed_precision",
            "typed_recall", "typed_f1", "typed_macro_f1", "hard_neg_false_redaction_rate",
            "latency_mean_ms", "latency_p50_ms", "latency_p95_ms"]


def _write(folder, f1_person, hn):
    folder.mkdir()
    with open(folder / "metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS_M)
        w.writeheader()
        for system in ("B0", "Ours"):
            w.writerow(dict(system=system, view="typed", entity="PERSON", support=10, n_pred=10,
                            tp_gold=5, tp_pred=5, precision=0.5, recall=0.5, f1=f1_person))
            w.writerow(dict(system=system, view="typed", entity="IN_PAN", support=4, n_pred=0,
                            tp_gold=0, tp_pred=0, precision="", recall=0.0, f1=0.0))
            w.writerow(dict(system=system, view="typed", entity="MICRO", support=14, n_pred=10,
                            tp_gold=5, tp_pred=5, precision=0.5, recall=0.36, f1=0.42))
    with open(folder / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS_S)
        w.writeheader()
        w.writerow(dict(system="Ours", description="x", hidden_precision=0.5, hidden_recall=0.4,
                        hidden_f1=0.44, typed_precision=0.5, typed_recall=0.36, typed_f1=0.42,
                        typed_macro_f1=0.3, hard_neg_false_redaction_rate=hn, latency_mean_ms=2.5,
                        latency_p50_ms=2.4, latency_p95_ms=4.0))


def test_table(tmp_path):
    _write(tmp_path / "a", 0.5, 0.2)
    _write(tmp_path / "b", 0.75, 0.05)
    md = table(tmp_path / "a", tmp_path / "b", title="T")
    assert "| PERSON | 10 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.750 | +0.250 |" in md
    assert "| IN_PAN | 4 | – | – | 0.000 | 0.000 | 0.000 | 0.000 | 0 |" in md
    assert md.count("MICRO") == 0 and md.count("**micro**") == 1
    assert "20.0% before, 5.0% after" in md
