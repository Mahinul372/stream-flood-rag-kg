"""Pooled + station-stratified evaluation for each exceedance task.

Protocol, fixed before seeing test results:
* train < 2015-10-01, validation 2015-10-01..2019-09-30,
  test >= 2019-10-01 (label days), 14-day embargo before boundaries;
* ML model and baselines are scored on validation and test;
* the ML decision threshold is chosen by max F1 on validation only
  (0.5 is also reported); baselines use their natural threshold 1.0;
* station-stratified test metrics use the pooled model's scores and
  the same validation-chosen threshold -- no per-station tuning;
* tasks/stations with very few test positives are flagged, and
  undefined ranking metrics are ``None``, never invented.
"""

from __future__ import annotations

from typing import Sequence

from ingestion.severn import SEVERN_STATIONS
from prediction.baseline import persistence_score, upstream_score
from prediction.gate import evaluate_label_gate
from prediction.labels import LABEL_DEFINITIONS, LABEL_NAMES
from prediction.metrics import best_f1_threshold, evaluate_scores
from prediction.model import train_logistic
from prediction.records import PredictionRow
from prediction.splits import SPLIT_NAMES, count_positive_events, split_rows

SPARSE_TEST_POSITIVES = 10


def _labelled(rows: Sequence[PredictionRow], label: str,
              ) -> tuple[list[PredictionRow], list[int]]:
    labelled = [row for row in rows if row.labels.get(label) is not None]
    return labelled, [int(row.labels[label]) for row in labelled]  # type: ignore[arg-type]


def evaluate_task(rows: list[PredictionRow], label: str) -> dict:
    grouped = split_rows(rows)
    train_rows, train_labels = _labelled(grouped["train"], label)
    validation_rows, validation_labels = _labelled(grouped["validation"], label)
    test_rows, test_labels = _labelled(grouped["test"], label)

    result: dict = {
        "label": label,
        "definition": LABEL_DEFINITIONS[label]["description"],
        "series": LABEL_DEFINITIONS[label]["series"],
        "counts": {
            split: {
                "labelled": len(_labelled(grouped[split], label)[0]),
                "positives": sum(_labelled(grouped[split], label)[1]),
                "positive_events": count_positive_events(grouped[split], label),
            }
            for split in SPLIT_NAMES
        },
        "positives_by_station_split": {
            station.key: {
                split: sum(1 for row in grouped[split]
                           if row.station_key == station.key
                           and row.labels.get(label) == 1)
                for split in SPLIT_NAMES
            }
            for station in SEVERN_STATIONS
        },
        "warnings": [],
    }
    gate = evaluate_label_gate(rows, label)
    result["gate"] = gate.as_dict()
    result["warnings"].extend(gate.warnings)
    if not gate.feasible:
        result["model_backend"] = None
        return result

    model = train_logistic(train_rows, train_labels)
    result["model_backend"] = model.backend
    validation_probs = model.predict_proba(validation_rows)
    if sum(validation_labels) > 0:
        chosen_threshold = best_f1_threshold(
            validation_labels, validation_probs)
        result["ml_threshold_source"] = "max F1 on validation"
    else:
        chosen_threshold = 0.5
        result["ml_threshold_source"] = (
            "fixed 0.5 fallback (no validation positives)")
    result["ml_threshold_chosen_on_validation"] = chosen_threshold

    def score_all(subset_rows, subset_labels):
        probs = model.predict_proba(subset_rows)
        persistence = [persistence_score(row, label) for row in subset_rows]
        upstream_pairs = [upstream_score(row, label) for row in subset_rows]
        upstream = [score for score, _ in upstream_pairs]
        return {
            "ml_logistic": evaluate_scores(
                subset_labels, probs, threshold=chosen_threshold,
                scores_are_probabilities=True),
            "ml_logistic_threshold_0p5": evaluate_scores(
                subset_labels, probs, threshold=0.5,
                scores_are_probabilities=True),
            "persistence_baseline": evaluate_scores(
                subset_labels, persistence, threshold=1.0),
            "upstream_baseline": evaluate_scores(
                subset_labels, upstream, threshold=1.0),
            "upstream_fallback_rows": sum(
                1 for _, fallback in upstream_pairs if fallback),
        }

    result["validation"] = score_all(validation_rows, validation_labels)
    result["test"] = score_all(test_rows, test_labels)

    # Station-stratified test metrics from the pooled model.
    test_probs = model.predict_proba(test_rows)
    stratified = {}
    for station in SEVERN_STATIONS:
        indices = [i for i, row in enumerate(test_rows)
                   if row.station_key == station.key]
        if not indices:
            stratified[station.key] = {"n": 0, "positives": 0}
            continue
        station_labels = [test_labels[i] for i in indices]
        station_probs = [test_probs[i] for i in indices]
        station_persistence = [persistence_score(test_rows[i], label)
                               for i in indices]
        entry = {
            "ml_logistic": evaluate_scores(
                station_labels, station_probs, threshold=chosen_threshold,
                scores_are_probabilities=True),
            "persistence_baseline": evaluate_scores(
                station_labels, station_persistence, threshold=1.0),
        }
        if sum(station_labels) < SPARSE_TEST_POSITIVES:
            entry["warning"] = (
                f"only {sum(station_labels)} test positives at this "
                "station; stratified metrics are unstable")
        stratified[station.key] = entry
    result["test_by_station"] = stratified
    return result


def evaluate_all(rows: list[PredictionRow]) -> dict:
    return {
        "protocol": {
            "split": ("chronological by label day; train <2015-10-01, "
                      "validation 2015-10-01..2019-09-30, "
                      "test >=2019-10-01; 14-day embargo before each "
                      "boundary (event blocking)"),
            "issue_time": "09:00 UTC at start of label water day",
            "features": "complete water days <= feature day only",
            "threshold_selection": "ML threshold by max F1 on validation only",
            "baselines": ("persistence and upstream ratios to published "
                          "thresholds, natural decision threshold 1.0"),
        },
        "tasks": {label: evaluate_task(rows, label) for label in LABEL_NAMES},
    }
