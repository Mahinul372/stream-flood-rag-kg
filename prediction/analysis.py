"""Calibration, operating-point, event-blocked and station-held-out
analysis for the Severn exceedance tasks.

Leakage discipline, applied throughout:

* models are trained on the training split only (in ``evaluate.py``;
  station-held-out refits exclude the held station's training rows);
* decision thresholds and Platt calibration parameters are selected
  on validation only -- for station-held-out, on validation rows from
  the *training* stations only, so the held station influences
  neither fitting nor selection;
* test rows are only ever scored at frozen thresholds/parameters;
* the climatology reference is the training prevalence, never the
  evaluated split's prevalence.

Where selection is impossible (e.g. QMED validation has zero
positives) the result says so explicitly instead of substituting a
test-derived value.
"""

from __future__ import annotations

import math
from statistics import median
from typing import Callable, Mapping, Sequence

from ingestion.severn import SEVERN_STATIONS
from prediction.baseline import persistence_score
from prediction.metrics import (
    average_precision,
    calibration_summary,
    evaluate_scores,
    threshold_sweep,
)
from prediction.model import train_gradient_boosting, train_logistic
from prediction.records import PredictionRow
from prediction.splits import split_rows

ML_MODELS = ("ml_logistic", "ml_gradient_boosting")
EVENT_GAP_DAYS = 14


# ---------------------------------------------------------------- Platt

def _logit(probability: float) -> float:
    clipped = min(max(probability, 1e-6), 1.0 - 1e-6)
    return math.log(clipped / (1.0 - clipped))


def fit_platt(y_true: Sequence[int],
              y_prob: Sequence[float]) -> tuple[float, float] | None:
    """Fit ``p_cal = sigmoid(a * logit(p) + b)`` by Newton iterations.

    Fit on validation only.  Returns ``None`` when the fitting set has
    a single class (no calibration mapping is identifiable).  A small
    ridge (1e-3 on ``a - 1`` and ``b``) keeps the fit finite when the
    validation scores separate the classes.
    """
    positives = sum(y_true)
    if positives == 0 or positives == len(y_true):
        return None
    logits = [_logit(prob) for prob in y_prob]
    a, b = 1.0, 0.0
    ridge = 1e-3
    for _ in range(100):
        grad_a = ridge * (a - 1.0)
        grad_b = ridge * b
        h_aa = h_ab = h_bb = ridge
        for truth, logit in zip(y_true, logits):
            prob = 1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, a * logit + b))))
            residual = prob - truth
            grad_a += residual * logit
            grad_b += residual
            curvature = prob * (1.0 - prob)
            h_aa += curvature * logit * logit
            h_ab += curvature * logit
            h_bb += curvature
        determinant = h_aa * h_bb - h_ab * h_ab
        if determinant == 0:
            break
        step_a = (h_bb * grad_a - h_ab * grad_b) / determinant
        step_b = (h_aa * grad_b - h_ab * grad_a) / determinant
        a -= step_a
        b -= step_b
        if abs(step_a) < 1e-10 and abs(step_b) < 1e-10:
            break
    return a, b


def apply_platt(probabilities: Sequence[float],
                parameters: tuple[float, float]) -> list[float]:
    a, b = parameters
    return [1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, a * _logit(p) + b))))
            for p in probabilities]


def calibration_block(*, train_prevalence: float,
                      validation_labels: Sequence[int],
                      validation_probs: Mapping[str, Sequence[float]],
                      test_labels: Sequence[int],
                      test_probs: Mapping[str, Sequence[float]]) -> dict:
    """Raw + validation-Platt-calibrated calibration per ML model."""
    block: dict = {
        "reference": ("climatology = constant training prevalence "
                      f"({train_prevalence:.6f}); Brier skill < 0 means "
                      "worse than climatology"),
        "bins": "10 equal-width bins over [0, 1]",
        "platt": ("sigmoid(a*logit(p)+b) fit on validation only, "
                  "applied frozen to test; ranking/AP unchanged when "
                  "a > 0"),
        "models": {},
    }
    for model in ML_MODELS:
        entry = {
            "validation_raw": calibration_summary(
                validation_labels, validation_probs[model],
                reference_prevalence=train_prevalence),
            "test_raw": calibration_summary(
                test_labels, test_probs[model],
                reference_prevalence=train_prevalence),
        }
        parameters = fit_platt(validation_labels, validation_probs[model])
        if parameters is None:
            entry["platt_status"] = (
                "unavailable: validation has a single class "
                f"({sum(validation_labels)} positives), so no "
                "calibration mapping can be fit without touching test")
            entry["platt_parameters"] = None
        else:
            entry["platt_status"] = "fit on validation"
            entry["platt_parameters"] = {
                "slope_a": parameters[0], "intercept_b": parameters[1]}
            entry["validation_platt_calibrated_in_sample"] = calibration_summary(
                validation_labels,
                apply_platt(validation_probs[model], parameters),
                reference_prevalence=train_prevalence)
            entry["test_platt_calibrated"] = calibration_summary(
                test_labels, apply_platt(test_probs[model], parameters),
                reference_prevalence=train_prevalence)
        block["models"][model] = entry
    return block


# ------------------------------------------------------- operating points

def _operating_point_entry(criterion: str, selection_source: str,
                           threshold: float,
                           validation_labels: Sequence[int],
                           validation_probs: Sequence[float],
                           test_labels: Sequence[int],
                           test_probs: Sequence[float]) -> dict:
    def summarise(labels, probs):
        metrics = evaluate_scores(labels, probs, threshold=threshold,
                                  scores_are_probabilities=True)
        return {key: metrics[key] for key in (
            "n", "positives", "tp", "fp", "tn", "fn",
            "precision", "recall", "f1")}
    validation = summarise(validation_labels, validation_probs)
    validation["alert_rate"] = (
        (validation["tp"] + validation["fp"]) / validation["n"]
        if validation["n"] else None)
    test = summarise(test_labels, test_probs)
    test["alert_rate"] = (
        (test["tp"] + test["fp"]) / test["n"] if test["n"] else None)
    return {
        "criterion": criterion,
        "selection_source": selection_source,
        "threshold": threshold,
        "validation": validation,
        "test_at_frozen_threshold": test,
    }


def operating_points(validation_labels: Sequence[int],
                     validation_probs: Sequence[float],
                     test_labels: Sequence[int],
                     test_probs: Sequence[float]) -> dict:
    """Operating points selected on validation only, scored on test.

    Criteria: max F1 / F0.5 / F2, max Youden J, highest precision at
    recall >= 0.80/0.90/0.95, highest recall at precision >=
    0.80/0.90, plus the fixed 0.5 reference (not selected anywhere).
    Test numbers are evaluation at the frozen threshold; no criterion
    reads test labels or scores.  With no validation positives every
    validation-selected point is reported unavailable.
    """
    result: dict = {
        "selection": "validation only; test scored at frozen thresholds",
        "points": [],
    }
    if sum(validation_labels) == 0:
        result["status"] = (
            "unavailable: validation has 0 positives, so no "
            "validation-selected operating point exists; only the "
            "fixed 0.5 reference is reported")
        result["points"].append(_operating_point_entry(
            "fixed_0p5_reference", "fixed a priori (not selected)", 0.5,
            validation_labels, validation_probs, test_labels, test_probs))
        result["validation_pr_curve"] = []
        return result
    result["status"] = "selected on validation"
    sweep = threshold_sweep(validation_labels, validation_probs)

    def add(criterion: str, entry: dict | None) -> None:
        if entry is None:
            result["points"].append({
                "criterion": criterion,
                "selection_source": "validation",
                "threshold": None,
                "status": "no validation threshold satisfies the criterion",
            })
        else:
            result["points"].append(_operating_point_entry(
                criterion, "validation", entry["threshold"],
                validation_labels, validation_probs,
                test_labels, test_probs))

    # Sweep is threshold-descending; max() keeps the first maximum,
    # i.e. the highest threshold (fewest alerts) among ties.
    add("max_f1", max(sweep, key=lambda e: e["f1"]))
    add("max_f0_5_precision_weighted", max(sweep, key=lambda e: e["f0_5"]))
    add("max_f2_recall_weighted", max(sweep, key=lambda e: e["f2"]))
    add("max_youden_j", max(sweep, key=lambda e: e["youden_j"]))
    for target in (0.80, 0.90, 0.95):
        candidates = [e for e in sweep if e["recall"] >= target]
        add(f"max_precision_at_recall>={target:.2f}",
            max(candidates, key=lambda e: e["precision"])
            if candidates else None)
    for target in (0.80, 0.90):
        candidates = [e for e in sweep if e["precision"] >= target]
        add(f"max_recall_at_precision>={target:.2f}",
            max(candidates, key=lambda e: e["recall"])
            if candidates else None)
    result["points"].append(_operating_point_entry(
        "fixed_0p5_reference", "fixed a priori (not selected)", 0.5,
        validation_labels, validation_probs, test_labels, test_probs))
    # Downsampled validation PR curve for figures (<= 201 points).
    step = max(1, len(sweep) // 200)
    result["validation_pr_curve"] = [
        {"threshold": entry["threshold"], "precision": entry["precision"],
         "recall": entry["recall"]}
        for entry in sweep[::step]]
    return result


# ---------------------------------------------------------- event-blocked

def positive_events(rows: Sequence[PredictionRow], label: str, *,
                    gap_days: int = EVENT_GAP_DAYS) -> list[dict]:
    """Exceedance events: positive label days (any station) separated
    by more than ``gap_days`` start a new event.  The event window is
    [first, last] positive day inclusive."""
    positive_days = sorted({row.label_day for row in rows
                            if row.labels.get(label) == 1})
    events: list[dict] = []
    for day in positive_days:
        if events and (day - events[-1]["end"]).days <= gap_days:
            events[-1]["end"] = day
            events[-1]["positive_days"] += 1
        else:
            events.append({"start": day, "end": day, "positive_days": 1})
    for event in events:
        event["span_days"] = (event["end"] - event["start"]).days + 1
    return events


def event_blocked_evaluation(rows: Sequence[PredictionRow],
                             labels: Sequence[int], label: str,
                             scores_by_model: Mapping[str, Sequence[float]],
                             thresholds: Mapping[str, float], *,
                             gap_days: int = EVENT_GAP_DAYS) -> dict:
    """Per-event detection + leave-one-event-out (LOEO) AP.

    Rows are dependent within a flood event, so pooled row metrics
    overstate the effective sample size.  This reports, per model:
    how many events are detected at the frozen threshold (any true
    positive in the event window), per-event recall, false alarms
    outside any event window, and the range of AP when each event
    window's rows are removed in turn (sensitivity to single events).
    """
    events = positive_events(rows, label, gap_days=gap_days)

    def event_index(row: PredictionRow) -> int | None:
        for index, event in enumerate(events):
            if event["start"] <= row.label_day <= event["end"]:
                return index
        return None

    row_event = [event_index(row) for row in rows]
    result: dict = {
        "definition": (
            f"positive label days (any station) separated by >{gap_days} "
            "days are separate events; window = first..last positive day"),
        "n_events": len(events),
        "events": [],
        "models": {},
    }
    for index, event in enumerate(events):
        indices = [i for i, owner in enumerate(row_event) if owner == index]
        result["events"].append({
            "event": index + 1,
            "start": event["start"].isoformat(),
            "end": event["end"].isoformat(),
            "span_days": event["span_days"],
            "positive_days": event["positive_days"],
            "n_rows_in_window": len(indices),
            "positives": sum(labels[i] for i in indices),
        })
    outside = [i for i, owner in enumerate(row_event) if owner is None]
    for model, scores in scores_by_model.items():
        threshold = thresholds[model]
        per_event = []
        for index, event in enumerate(events):
            indices = [i for i, owner in enumerate(row_event)
                       if owner == index]
            positive_indices = [i for i in indices if labels[i] == 1]
            tp = sum(1 for i in positive_indices if scores[i] >= threshold)
            per_event.append({
                "event": index + 1,
                "start": event["start"].isoformat(),
                "positives": len(positive_indices),
                "tp": tp,
                "fn": len(positive_indices) - tp,
                "recall": tp / len(positive_indices)
                if positive_indices else None,
                "detected": tp > 0,
                "fp_in_window": sum(
                    1 for i in indices
                    if labels[i] == 0 and scores[i] >= threshold),
                "max_score_on_positives": (
                    max(scores[i] for i in positive_indices)
                    if positive_indices else None),
            })
        loeo_ap = []
        for index in range(len(events)):
            kept = [i for i, owner in enumerate(row_event) if owner != index]
            kept_labels = [labels[i] for i in kept]
            if sum(kept_labels) == 0:
                loeo_ap.append(None)
            else:
                loeo_ap.append(average_precision(
                    kept_labels, [scores[i] for i in kept]))
        valid_loeo = [value for value in loeo_ap if value is not None]
        result["models"][model] = {
            "threshold": threshold,
            "events_detected": sum(1 for e in per_event if e["detected"]),
            "event_detection_rate": (
                sum(1 for e in per_event if e["detected"]) / len(per_event)
                if per_event else None),
            "median_per_event_recall": (
                median([e["recall"] for e in per_event
                        if e["recall"] is not None]) if per_event else None),
            "undetected_events": [e["event"] for e in per_event
                                  if not e["detected"]],
            "false_alarms_outside_event_windows": sum(
                1 for i in outside if scores[i] >= threshold),
            "n_rows_outside_event_windows": len(outside),
            "leave_one_event_out_ap": {
                "min": min(valid_loeo) if valid_loeo else None,
                "median": median(valid_loeo) if valid_loeo else None,
                "max": max(valid_loeo) if valid_loeo else None,
                "per_event": loeo_ap,
            },
            "per_event": per_event,
        }
    return result


# -------------------------------------------------------- station-held-out

def _labelled(rows: Sequence[PredictionRow],
              label: str) -> tuple[list[PredictionRow], list[int]]:
    labelled = [row for row in rows if row.labels.get(label) is not None]
    return labelled, [int(row.labels[label]) for row in labelled]  # type: ignore[arg-type]


def station_held_out(rows: list[PredictionRow], label: str) -> dict:
    """Leave-one-station-out sensitivity.

    For each station: refit both ML models on training rows from the
    other stations, choose thresholds on validation rows from the
    other stations, and score the held station's test rows.  The held
    station contributes no training labels and no selection signal.
    Caveats: the held station's one-hot indicator is unseen in
    training (its coefficient/weight is therefore inert), and
    downstream training rows still use the held station as an
    *upstream feature* where applicable -- that is input data
    available at issue time, not label leakage, but it means this is
    a label-held-out sensitivity, not a fully ungauged-catchment test.
    """
    grouped = split_rows(rows)
    trainers: dict[str, Callable] = {
        "ml_logistic": train_logistic,
        "ml_gradient_boosting": train_gradient_boosting,
    }
    result: dict = {
        "protocol": (
            "refit on train rows from other stations; threshold by max "
            "F1 on validation rows from other stations (0.5 fallback "
            "if none positive); score held station test rows"),
        "caveats": (
            "held station one-hot unseen in training; downstream "
            "training rows may use the held station as upstream input "
            "feature (available at issue time), so this is "
            "label-held-out, not ungauged-catchment, sensitivity"),
        "stations": {},
    }
    for station in SEVERN_STATIONS:
        held = station.key
        train_rows, train_labels = _labelled(
            [r for r in grouped["train"] if r.station_key != held], label)
        validation_rows, validation_labels = _labelled(
            [r for r in grouped["validation"] if r.station_key != held],
            label)
        test_rows, test_labels = _labelled(
            [r for r in grouped["test"] if r.station_key == held], label)
        entry: dict = {
            "held_station": held,
            "training_stations": [s.key for s in SEVERN_STATIONS
                                  if s.key != held],
            "n_train": len(train_rows),
            "train_positives": sum(train_labels),
            "n_validation_for_threshold": len(validation_rows),
            "validation_positives_for_threshold": sum(validation_labels),
            "n_test": len(test_rows),
            "test_positives": sum(test_labels),
            "models": {},
        }
        if not test_rows:
            entry["status"] = "no labelled test rows at held station"
            result["stations"][held] = entry
            continue
        if sum(train_labels) == 0 or sum(train_labels) == len(train_labels):
            entry["status"] = "training rows from other stations are single-class"
            result["stations"][held] = entry
            continue
        entry["status"] = "evaluated"
        for model_name, trainer in trainers.items():
            model = trainer(train_rows, train_labels)
            validation_probs = model.predict_proba(validation_rows)
            if sum(validation_labels) > 0:
                sweep = threshold_sweep(validation_labels, validation_probs)
                threshold = max(sweep, key=lambda e: e["f1"])["threshold"]
                threshold_source = "max F1 on other-station validation"
            else:
                threshold = 0.5
                threshold_source = "fixed 0.5 fallback (no validation positives)"
            entry["models"][model_name] = {
                "backend": model.backend,
                "threshold": threshold,
                "threshold_source": threshold_source,
                "test": evaluate_scores(
                    test_labels, model.predict_proba(test_rows),
                    threshold=threshold, scores_are_probabilities=True),
            }
        entry["models"]["persistence_baseline"] = {
            "threshold": 1.0,
            "threshold_source": "natural ratio threshold",
            "test": evaluate_scores(
                test_labels,
                [persistence_score(row, label) for row in test_rows],
                threshold=1.0),
        }
        if sum(test_labels) < 10:
            entry["warning"] = (
                f"only {sum(test_labels)} test positives at held "
                "station; held-out metrics are unstable")
        result["stations"][held] = entry
    return result
