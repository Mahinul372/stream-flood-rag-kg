"""Calibration, operating-point, event-blocked, station-held-out and
second-model tests.  The leakage tests are the point: selection must
come from validation (or other-station validation), never test."""

import math
import random
from datetime import date, timedelta

import pytest

from prediction.analysis import (
    apply_platt,
    event_blocked_evaluation,
    fit_platt,
    operating_points,
    positive_events,
    station_held_out,
)
from prediction.features import FEATURE_NAMES
from prediction.metrics import (
    calibration_summary,
    expected_calibration_error,
    log_loss,
    reliability_bins,
    threshold_sweep,
)
from prediction.model import train_gradient_boosting, train_logistic
from prediction.records import PredictionRow


def _row(station="bewdley", day=date(2020, 1, 1), label=0, split="test",
         signal=0.0):
    features = {name: 0.0 for name in FEATURE_NAMES}
    features["log_flow_max_over_primary"] = signal
    features["log_flow_mean_over_q05"] = signal
    return PredictionRow(station, day - timedelta(days=1), features,
                         {"primary": label}, split=split)


def test_log_loss_and_reliability_bins_known_values():
    assert log_loss([1, 0], [0.9, 0.1]) == pytest.approx(-math.log(0.9))
    # Confidently wrong is heavily penalised but finite (clipping).
    assert log_loss([1], [0.0]) > 30
    bins = reliability_bins([1, 0, 1, 0], [0.95, 0.05, 1.0, 0.55])
    assert bins[0]["n"] == 1 and bins[0]["observed_frequency"] == 0.0
    assert bins[9]["n"] == 2 and bins[9]["observed_frequency"] == 1.0
    assert bins[5]["mean_predicted"] == pytest.approx(0.55)
    assert bins[1]["n"] == 0 and bins[1]["observed_frequency"] is None
    with pytest.raises(ValueError):
        reliability_bins([1], [1.5])


def test_calibration_summary_climatology_skill():
    summary = calibration_summary([1, 0, 0, 0], [0.8, 0.2, 0.1, 0.1],
                                  reference_prevalence=0.25)
    assert summary["brier"] == pytest.approx(0.025)
    assert summary["ece"] == pytest.approx(0.15)
    assert summary["brier_skill_vs_climatology"] > 0
    # Worse-than-climatology probabilities give negative skill.
    bad = calibration_summary([1, 0], [0.01, 0.99],
                              reference_prevalence=0.5)
    assert bad["brier_skill_vs_climatology"] < 0
    assert expected_calibration_error([1, 0], [1.0, 0.0]) == 0.0
    # Single-class split: Brier skill vs climatology is undefined.
    single = calibration_summary([0, 0], [0.1, 0.2],
                                 reference_prevalence=0.25)
    assert single["brier_skill_vs_climatology"] is None


def test_platt_fit_and_single_class_unavailable():
    labels = [1, 1, 1, 0, 0, 0, 1, 0]
    probs = [0.99, 0.98, 0.97, 0.9, 0.85, 0.8, 0.95, 0.88]  # overconfident
    parameters = fit_platt(labels, probs)
    assert parameters is not None
    calibrated = apply_platt(probs, parameters)
    assert log_loss(labels, calibrated) < log_loss(labels, probs)
    assert fit_platt([0, 0, 0], [0.1, 0.2, 0.3]) is None
    assert fit_platt([1, 1], [0.9, 0.8]) is None


def test_threshold_sweep_exact_and_grouped_ties():
    sweep = threshold_sweep([1, 0, 1, 0], [0.9, 0.9, 0.5, 0.1])
    assert [entry["threshold"] for entry in sweep] == [0.9, 0.5, 0.1]
    assert sweep[0]["tp"] == 1 and sweep[0]["fp"] == 1
    assert sweep[1]["recall"] == 1.0 and sweep[1]["precision"] == 2 / 3
    assert sweep[2]["alert_rate"] == 1.0


def test_operating_points_selected_on_validation_not_test():
    # Validation optimum (max F1) is 0.6; test labels would prefer 0.95.
    validation_labels = [1, 1, 0, 0]
    validation_probs = [0.9, 0.6, 0.4, 0.1]
    test_labels = [0, 1, 0, 0]
    test_probs = [0.95, 0.6, 0.4, 0.1]
    result = operating_points(validation_labels, validation_probs,
                              test_labels, test_probs)
    points = {point["criterion"]: point for point in result["points"]}
    assert points["max_f1"]["threshold"] == 0.6
    assert points["max_f1"]["selection_source"] == "validation"
    # Test is only scored at the frozen threshold.
    assert points["max_f1"]["test_at_frozen_threshold"]["tp"] == 1
    assert points["max_f1"]["test_at_frozen_threshold"]["fp"] == 1
    assert "max_precision_at_recall>=0.95" in points
    assert points["fixed_0p5_reference"]["threshold"] == 0.5


def test_operating_points_unavailable_without_validation_positives():
    result = operating_points([0, 0], [0.2, 0.8], [1, 0], [0.9, 0.1])
    assert "unavailable" in result["status"]
    assert [p["criterion"] for p in result["points"]] == [
        "fixed_0p5_reference"]


def test_positive_events_and_event_blocked_evaluation():
    rows, labels, scores = [], [], []
    # Two events: days 0-2 (positives) and day 40; negatives between.
    for offset in range(50):
        label = 1 if offset in (0, 1, 2, 40) else 0
        rows.append(_row(day=date(2020, 1, 1) + timedelta(days=offset),
                         label=label))
        labels.append(label)
        # First event detected, second missed, one outside false alarm.
        scores.append(0.9 if offset in (0, 1) else
                      0.8 if offset == 20 else 0.1)
    events = positive_events(rows, "primary")
    assert len(events) == 2 and events[0]["positive_days"] == 3
    result = event_blocked_evaluation(
        rows, labels, "primary", {"ml_logistic": scores},
        {"ml_logistic": 0.5})
    model = result["models"]["ml_logistic"]
    assert result["n_events"] == 2
    assert model["events_detected"] == 1
    assert model["undetected_events"] == [2]
    assert model["false_alarms_outside_event_windows"] == 1
    loeo = model["leave_one_event_out_ap"]
    assert loeo["min"] is not None and loeo["max"] >= loeo["min"]
    assert model["per_event"][0]["recall"] == pytest.approx(2 / 3)


def _synthetic_rows():
    rng = random.Random(7)
    rows = []
    stations = ["montford", "buildwas", "bewdley", "saxons_lode",
                "haw_bridge"]
    for split, start, days in (("train", date(2012, 1, 1), 700),
                               ("validation", date(2016, 1, 1), 400),
                               ("test", date(2020, 1, 1), 400)):
        for station in stations:
            for offset in range(days):
                signal = rng.gauss(0, 1)
                label = 1 if signal + rng.gauss(0, 0.6) > 1.0 else 0
                rows.append(_row(station=station,
                                 day=start + timedelta(days=offset),
                                 label=label, split=split, signal=signal))
    return rows


def test_station_held_out_excludes_held_station_from_selection():
    rows = _synthetic_rows()
    result = station_held_out(rows, "primary")
    assert set(result["stations"]) == {
        "montford", "buildwas", "bewdley", "saxons_lode", "haw_bridge"}
    for station_key, entry in result["stations"].items():
        assert station_key not in entry["training_stations"]
        assert entry["status"] == "evaluated"
        # Training/validation counts exclude the held station's rows.
        assert entry["n_train"] == 4 * 700
        assert entry["n_validation_for_threshold"] == 4 * 400
        assert entry["n_test"] == 400
        for model in ("ml_logistic", "ml_gradient_boosting"):
            metrics = entry["models"][model]["test"]
            assert metrics["average_precision"] > 0.5
            assert entry["models"][model]["threshold_source"] == \
                "max F1 on other-station validation"


def test_logistic_backends_solve_same_objective():
    rows = _synthetic_rows()
    train = [r for r in rows if r.split == "train"]
    labels = [r.labels["primary"] for r in train]
    newton = train_logistic(train, labels, backend="numpy_newton")
    assert newton.backend == "numpy_newton_logistic_regression"
    try:
        sklearn_model = train_logistic(train, labels, backend="sklearn")
    except ImportError:
        pytest.skip("scikit-learn not installed")
    for weight_newton, weight_sklearn in zip(newton.weights,
                                             sklearn_model.weights):
        assert weight_newton == pytest.approx(weight_sklearn, abs=1e-3)
    assert newton.intercept == pytest.approx(sklearn_model.intercept,
                                             abs=1e-3)


def test_gradient_boosting_fallback_learns_signal():
    rows = _synthetic_rows()
    train = [r for r in rows if r.split == "train"]
    test = [r for r in rows if r.split == "test"]
    labels = [r.labels["primary"] for r in train]
    test_labels = [r.labels["primary"] for r in test]
    from prediction.metrics import average_precision
    stump_model = train_gradient_boosting(train, labels,
                                          backend="numpy_stumps")
    assert stump_model.backend == "numpy_gradient_boosted_stumps"
    assert average_precision(
        test_labels, stump_model.predict_proba(test)) > 0.7
    try:
        sklearn_model = train_gradient_boosting(train, labels,
                                                backend="sklearn")
    except ImportError:
        pytest.skip("scikit-learn not installed")
    assert sklearn_model.backend == "sklearn_hist_gradient_boosting"
    assert average_precision(
        test_labels, sklearn_model.predict_proba(test)) > 0.7
