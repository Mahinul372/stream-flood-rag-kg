"""Pooled + station-stratified evaluation for each exceedance task.

Protocol, fixed before seeing test results:
* train < 2015-10-01, validation 2015-10-01..2019-09-30,
  test >= 2019-10-01 (label days), 14-day embargo before boundaries;
* two ML models (logistic regression, gradient-boosted trees) and
  the persistence/upstream baselines are scored on validation and
  test; hyperparameters are fixed a priori, not tuned on any split;
* each ML decision threshold is chosen by max F1 on validation only
  (0.5 is also reported); baselines use their natural threshold 1.0;
* calibration (Brier/log loss/ECE/reliability bins, climatology
  reference from training prevalence, Platt fit on validation),
  operating points (selected on validation only), event-blocked
  evaluation and leave-one-station-out sensitivity are reported per
  task -- see ``prediction/analysis.py`` for the leakage discipline;
* station-stratified test metrics use the pooled models' scores and
  the same validation-chosen thresholds -- no per-station tuning;
* tasks/stations with very few test positives are flagged, and
  undefined ranking metrics are ``None``, never invented.
"""

from __future__ import annotations

from typing import Sequence

from ingestion.severn import SEVERN_STATIONS
from prediction.analysis import (
    ML_MODELS,
    calibration_block,
    event_blocked_evaluation,
    operating_points,
    station_held_out,
)
from prediction.baseline import persistence_score, upstream_score
from prediction.gate import evaluate_label_gate
from prediction.labels import LABEL_DEFINITIONS, LABEL_NAMES
from prediction.metrics import best_f1_threshold, evaluate_scores
from prediction.model import (
    GRADIENT_BOOSTING_HYPERPARAMETERS,
    train_gradient_boosting,
    train_logistic,
)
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
        result["model_backends"] = {}
        return result

    models = {
        "ml_logistic": train_logistic(train_rows, train_labels),
        "ml_gradient_boosting": train_gradient_boosting(
            train_rows, train_labels),
    }
    result["model_backend"] = models["ml_logistic"].backend
    result["model_backends"] = {
        name: model.backend for name, model in models.items()}
    result["gradient_boosting_hyperparameters"] = (
        models["ml_gradient_boosting"].hyperparameters)
    result["train_prevalence"] = (
        sum(train_labels) / len(train_labels) if train_labels else None)

    validation_probs = {name: model.predict_proba(validation_rows)
                        for name, model in models.items()}
    test_probs = {name: model.predict_proba(test_rows)
                  for name, model in models.items()}
    thresholds: dict[str, float] = {}
    threshold_sources: dict[str, str] = {}
    for name in ML_MODELS:
        if sum(validation_labels) > 0:
            thresholds[name] = best_f1_threshold(
                validation_labels, validation_probs[name])
            threshold_sources[name] = "max F1 on validation"
        else:
            thresholds[name] = 0.5
            threshold_sources[name] = (
                "fixed 0.5 fallback (no validation positives)")
    result["ml_thresholds_chosen_on_validation"] = thresholds
    result["ml_threshold_sources"] = threshold_sources
    # Backwards-compatible single-model keys (logistic).
    result["ml_threshold_chosen_on_validation"] = thresholds["ml_logistic"]
    result["ml_threshold_source"] = threshold_sources["ml_logistic"]

    def score_all(subset_rows, subset_labels, subset_probs):
        persistence = [persistence_score(row, label) for row in subset_rows]
        upstream_pairs = [upstream_score(row, label) for row in subset_rows]
        upstream = [score for score, _ in upstream_pairs]
        scored = {}
        for name in ML_MODELS:
            scored[name] = evaluate_scores(
                subset_labels, subset_probs[name],
                threshold=thresholds[name], scores_are_probabilities=True)
            scored[f"{name}_threshold_0p5"] = evaluate_scores(
                subset_labels, subset_probs[name], threshold=0.5,
                scores_are_probabilities=True)
        scored["persistence_baseline"] = evaluate_scores(
            subset_labels, persistence, threshold=1.0)
        scored["upstream_baseline"] = evaluate_scores(
            subset_labels, upstream, threshold=1.0)
        scored["upstream_fallback_rows"] = sum(
            1 for _, fallback in upstream_pairs if fallback)
        return scored

    result["validation"] = score_all(
        validation_rows, validation_labels, validation_probs)
    result["test"] = score_all(test_rows, test_labels, test_probs)

    # Station-stratified test metrics from the pooled models.
    stratified = {}
    for station in SEVERN_STATIONS:
        indices = [i for i, row in enumerate(test_rows)
                   if row.station_key == station.key]
        if not indices:
            stratified[station.key] = {"n": 0, "positives": 0}
            continue
        station_labels = [test_labels[i] for i in indices]
        entry = {
            name: evaluate_scores(
                station_labels, [test_probs[name][i] for i in indices],
                threshold=thresholds[name], scores_are_probabilities=True)
            for name in ML_MODELS
        }
        entry["persistence_baseline"] = evaluate_scores(
            station_labels,
            [persistence_score(test_rows[i], label) for i in indices],
            threshold=1.0)
        if sum(station_labels) < SPARSE_TEST_POSITIVES:
            entry["warning"] = (
                f"only {sum(station_labels)} test positives at this "
                "station; stratified metrics are unstable")
        stratified[station.key] = entry
    result["test_by_station"] = stratified

    # Calibration, operating points, event-blocked, station-held-out.
    result["calibration"] = calibration_block(
        train_prevalence=result["train_prevalence"],
        validation_labels=validation_labels,
        validation_probs=validation_probs,
        test_labels=test_labels,
        test_probs=test_probs)
    result["operating_points"] = {
        name: operating_points(validation_labels, validation_probs[name],
                               test_labels, test_probs[name])
        for name in ML_MODELS
    }
    event_scores = {
        **test_probs,
        "persistence_baseline": [
            persistence_score(row, label) for row in test_rows],
    }
    result["event_blocked_test"] = event_blocked_evaluation(
        test_rows, test_labels, label, event_scores,
        {**thresholds, "persistence_baseline": 1.0})
    validation_event_scores = {
        **validation_probs,
        "persistence_baseline": [
            persistence_score(row, label) for row in validation_rows],
    }
    result["event_blocked_validation"] = event_blocked_evaluation(
        validation_rows, validation_labels, label,
        validation_event_scores,
        {**thresholds, "persistence_baseline": 1.0})
    result["station_held_out"] = station_held_out(rows, label)
    # Pooled-model AP at each station alongside the held-out AP, so the
    # sensitivity gap is readable without cross-referencing blocks.
    for station_key, held in result["station_held_out"]["stations"].items():
        pooled = stratified.get(station_key, {})
        held["pooled_model_test_average_precision"] = {
            name: (pooled[name]["average_precision"]
                   if name in pooled else None)
            for name in (*ML_MODELS, "persistence_baseline")
        }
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
            "models": ("class-weighted L2 logistic regression and "
                       "class-weighted gradient-boosted trees; "
                       "hyperparameters fixed a priori "
                       f"({GRADIENT_BOOSTING_HYPERPARAMETERS}), not "
                       "tuned on validation or test"),
            "threshold_selection": (
                "each ML threshold by max F1 on validation only; "
                "operating points likewise validation-selected; "
                "test scored at frozen thresholds"),
            "calibration": (
                "Brier/log loss/ECE/reliability bins vs training-"
                "prevalence climatology; Platt scaling fit on "
                "validation only"),
            "event_blocked": (
                "events = positive label days separated by >14 days; "
                "per-event detection/recall and leave-one-event-out AP"),
            "station_held_out": (
                "leave-one-station-out refits; thresholds from "
                "other-station validation only"),
            "baselines": ("persistence and upstream ratios to published "
                          "thresholds, natural decision threshold 1.0"),
        },
        "tasks": {label: evaluate_task(rows, label) for label in LABEL_NAMES},
    }
