#!/usr/bin/env python3
"""Train and export the live serving artifact (primary task).

Procedure, fixed to keep the reported test metrics honest:

1. Fit the class-weighted L2 logistic regression on the *training*
   split only and score the *validation* split.
2. Select the operating threshold (max F1) and fit the Platt
   calibration map on validation only -- the same selection protocol
   as ``prediction/evaluate.py``.
3. Refit the same model specification on train+validation for the
   served weights.  The threshold and Platt parameters from step 2
   are frozen into the artifact, not re-selected on data the final
   model trained on.
4. The test split is never read for fitting or selection.  Test
   metrics quoted in the artifact are the offline protocol model's
   (train-only) numbers from ``results/prediction/metrics.json``,
   labelled as such; they are not metrics of the refit artifact.

Embargo-excluded rows are not used.  The solver is the deterministic
Newton/IRLS backend (``prediction.model``), which solves the same
objective as scikit-learn's ``LogisticRegression(C=1/l2,
class_weight="balanced")``; there is no randomness to seed, and the
artifact contains no wall-clock timestamp, so regenerating from the
same derived dataset reproduces it byte for byte.

Usage::

    .venv/bin/python scripts/train_serving_model.py \
        [--dataset data/processed/severn_prediction_dataset.csv] \
        [--output results/prediction/serving_model.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ingestion.severn import NRFA_ACKNOWLEDGEMENT  # noqa: E402
from prediction.analysis import apply_platt, fit_platt  # noqa: E402
from prediction.dataset import rows_from_csv  # noqa: E402
from prediction.features import FEATURE_NAMES  # noqa: E402
from prediction.metrics import best_f1_threshold, evaluate_scores  # noqa: E402
from prediction.model import train_logistic  # noqa: E402
from prediction.serving import (  # noqa: E402
    ARTIFACT_SCHEMA_VERSION,
    MODEL_VERSION,
    TASK,
)

L2 = 1.0
SEED = 0  # recorded for reproducibility; the Newton solver is deterministic


def _labelled(rows, splits):
    subset = [r for r in rows
              if r.split in splits and r.labels.get(TASK) is not None]
    return subset, [int(r.labels[TASK]) for r in subset]


def _window(rows):
    days = sorted(r.label_day for r in rows)
    return {"label_day_min": days[0].isoformat(),
            "label_day_max": days[-1].isoformat(),
            "rows_labelled_primary": len(rows)}


def build_artifact(dataset_path: Path) -> dict:
    rows = rows_from_csv(dataset_path)
    train_rows, train_labels = _labelled(rows, ("train",))
    validation_rows, validation_labels = _labelled(rows, ("validation",))
    final_rows, final_labels = _labelled(rows, ("train", "validation"))

    # Steps 1-2: selection on validation with the train-only model.
    selection_model = train_logistic(
        train_rows, train_labels, l2=L2, backend="numpy_newton")
    validation_probs = selection_model.predict_proba(validation_rows)
    threshold_raw = best_f1_threshold(validation_labels, validation_probs)
    platt = fit_platt(validation_labels, validation_probs)
    if platt is None:
        raise SystemExit("Platt calibration not identifiable on validation")
    threshold_calibrated = apply_platt([threshold_raw], platt)[0]
    validation_at_threshold = evaluate_scores(
        validation_labels, validation_probs, threshold=threshold_raw,
        scores_are_probabilities=True)

    # Step 3: refit on train+validation; selection stays frozen.
    final_model = train_logistic(
        final_rows, final_labels, l2=L2, backend="numpy_newton")

    # Station thresholds: published NRFA derived values, taken from the
    # dataset manifest built alongside the derived dataset.
    manifest_path = dataset_path.parent / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    station_thresholds = manifest["sources"]["nrfa_thresholds"]["thresholds"]

    # Offline protocol metrics for reference (train-only model).
    metrics_path = ROOT / "results" / "prediction" / "metrics.json"
    offline = json.loads(metrics_path.read_text(encoding="utf-8"))
    task_metrics = offline["tasks"][TASK]
    test_logistic = task_metrics["test"]["ml_logistic"]
    test_calibrated = task_metrics["calibration"]["models"][
        "ml_logistic"]["test_platt_calibrated"]

    return {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "model_version": MODEL_VERSION,
        "task": TASK,
        "task_definition": (
            "Next water day daily-max flow >= min(bankfull, QMED) "
            "where both published, else the published threshold "
            "(Saxons Lode: bankfull). Water day runs 09:00 UTC to "
            "08:59 UTC next day; features use complete water days up "
            "to the feature day only."),
        "reach": "River Severn (non-tidal), Montford to Haw Bridge",
        "model": {
            "type": "logistic_regression",
            "backend": final_model.backend,
            "objective": (
                "mean class-weighted (balanced) log loss + "
                "(l2/(2n))*||w||^2, unpenalised intercept; same "
                "objective as scikit-learn LogisticRegression("
                "C=1/l2, class_weight='balanced')"),
            "l2": L2,
            "class_weight": "balanced",
            "seed": SEED,
            "deterministic": (
                "Newton/IRLS solver, no randomness; artifact has no "
                "timestamp and regenerates byte-identically from the "
                "same derived dataset"),
            "preprocessing": (
                "median imputation and standardisation fit on the "
                "final training rows (train+validation)"),
        },
        "feature_names": list(FEATURE_NAMES),
        "medians": final_model.medians,
        "means": final_model.means,
        "scales": final_model.scales,
        "weights": final_model.weights,
        "intercept": final_model.intercept,
        "platt_calibration": {
            "a": platt[0],
            "b": platt[1],
            "formula": "p_calibrated = sigmoid(a*logit(p_raw) + b)",
            "fit_on": (
                "validation split only, scored by the train-only "
                "model; frozen before the train+validation refit"),
            "why": (
                "class weighting distorts raw probabilities; the "
                "calibrated value is the served probability"),
        },
        "operating_threshold": {
            "raw_score": threshold_raw,
            "calibrated_probability": threshold_calibrated,
            "criterion": "max F1 on validation",
            "selected_with": (
                "train-only model scored on validation; frozen "
                "before the train+validation refit, not re-selected "
                "on final training data"),
            "validation_at_threshold": {
                key: validation_at_threshold[key]
                for key in ("n", "positives", "precision", "recall", "f1")
            },
        },
        "training": {
            "dataset": dataset_path.name,
            "dataset_sha256": hashlib.sha256(
                dataset_path.read_bytes()).hexdigest(),
            "splits_used_for_final_weights": ["train", "validation"],
            "splits_excluded": ["embargo_excluded", "test"],
            "split_definition": (
                "chronological by label day; train <2015-10-01, "
                "validation 2015-10-01..2019-09-16 (14-day embargo "
                "before 2019-10-01), test >=2019-10-01 untouched"),
            "final_training_window": _window(final_rows),
            "final_training_positives": sum(final_labels),
            "final_training_prevalence": (
                sum(final_labels) / len(final_labels)),
            "selection_model_window": _window(train_rows),
            "validation_window": _window(validation_rows),
            "validation_positives": sum(validation_labels),
        },
        "offline_metrics_reference": {
            "note": (
                "Metrics of the offline protocol model (trained on "
                "the training split only), from "
                "results/prediction/metrics.json. The served artifact "
                "is refit on train+validation, so these are reference "
                "skill estimates, not test metrics of the artifact "
                "itself; the test split was not used to fit or select "
                "anything in this artifact."),
            "test_average_precision_logistic": (
                test_logistic["average_precision"]),
            "test_average_precision_gradient_boosting": (
                task_metrics["test"]["ml_gradient_boosting"]
                ["average_precision"]),
            "test_average_precision_persistence": (
                task_metrics["test"]["persistence_baseline"]
                ["average_precision"]),
            "test_brier_raw_logistic": test_logistic["brier"],
            "test_brier_platt_calibrated_logistic": (
                test_calibrated["brier"]),
            "test_ece_platt_calibrated_logistic": test_calibrated["ece"],
        },
        "station_thresholds": station_thresholds,
        "thresholds_provenance": (
            "NRFA published station metadata (bankfull/QMED/Q05), "
            "derived values only; raw NRFA data stays in the "
            "gitignored local cache. " + NRFA_ACKNOWLEDGEMENT),
        "serving_contract": {
            "issue_time": (
                "09:00 UTC at the start of the label water day; "
                "serving later in the label day is flagged"),
            "inputs": (
                "complete water days up to the feature day "
                "(label day - 1): daily mean/max flow and daily max "
                "level for the station, daily mean/max flow for the "
                "upstream station; core inputs are flow mean on "
                "feature day and day before and flow max on feature "
                "day"),
            "leakage_guard": (
                "inputs after the feature day or available after the "
                "issue time are rejected; stale/missing core inputs "
                "return insufficient_data, never a fabricated "
                "probability"),
            "sources": (
                "ea_realtime (15-minute flow aggregated to complete "
                "water days; level excluded, datum mismatch; no flow "
                "measure at Haw Bridge), ea_hydrology (training-"
                "identical daily series), warehouse "
                "(gold.station_daily_summary)"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        default=str(ROOT / "data" / "processed"
                    / "severn_prediction_dataset.csv"))
    parser.add_argument(
        "--output",
        default=str(ROOT / "results" / "prediction" / "serving_model.json"))
    args = parser.parse_args()

    artifact = build_artifact(Path(args.dataset))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(artifact, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"wrote {output} ({output.stat().st_size} bytes)")
    print(f"model_version={artifact['model_version']} "
          f"training rows={artifact['training']['final_training_window']}"
          f" positives={artifact['training']['final_training_positives']}")
    print(f"operating threshold raw="
          f"{artifact['operating_threshold']['raw_score']:.6f} "
          f"calibrated="
          f"{artifact['operating_threshold']['calibrated_probability']:.6f}")
    print(f"platt a={artifact['platt_calibration']['a']:.6f} "
          f"b={artifact['platt_calibration']['b']:.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
