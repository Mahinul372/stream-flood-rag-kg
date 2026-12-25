#!/usr/bin/env python3
"""Below-threshold subset AP for the primary exceedance task.

The pooled test AP includes days already above the primary threshold,
which are easier. This script retrains the same models on the same
chronological train split and reports test AP restricted to days whose
feature-day maximum flow starts below the primary threshold
(log_flow_max_over_primary < 0). Writes
results/prediction/below_threshold_ap.csv.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prediction.baseline import persistence_score  # noqa: E402
from prediction.dataset import rows_from_csv  # noqa: E402
from prediction.metrics import average_precision  # noqa: E402
from prediction.model import train_gradient_boosting, train_logistic  # noqa: E402
from prediction.splits import split_rows  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def labelled(rows):
    rows = [r for r in rows if r.labels.get("primary") is not None]
    return rows, [int(r.labels["primary"]) for r in rows]


def main() -> int:
    rows = rows_from_csv(ROOT / "data/processed/severn_prediction_dataset.csv")
    grouped = split_rows(rows)
    train_rows, train_labels = labelled(grouped["train"])
    test_rows, test_labels = labelled(grouped["test"])
    below = [i for i, r in enumerate(test_rows)
             if r.features["log_flow_max_over_primary"] < 0]
    scores = {
        "gradient_boosting": train_gradient_boosting(
            train_rows, train_labels).predict_proba(test_rows),
        "logistic": train_logistic(
            train_rows, train_labels).predict_proba(test_rows),
        "persistence": [persistence_score(r, "primary") for r in test_rows],
    }
    out = ROOT / "results/prediction/below_threshold_ap.csv"
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["subset", "model", "n", "positives",
                         "average_precision"])
        for model, probs in scores.items():
            writer.writerow(["all_test", model, len(test_rows),
                             sum(test_labels),
                             f"{average_precision(test_labels, probs):.4f}"])
            writer.writerow([
                "starts_below_threshold", model, len(below),
                sum(test_labels[i] for i in below),
                f"{average_precision([test_labels[i] for i in below], [probs[i] for i in below]):.4f}"])
    print(out.read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
