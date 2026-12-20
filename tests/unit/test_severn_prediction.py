"""Severn prediction tests: labels, leakage, splits, model, gate."""

import math
from datetime import date, timedelta

import pytest

from ingestion.nrfa import StationThresholds
from ingestion.records import DailyRecord
from prediction.baseline import persistence_score, upstream_score
from prediction.dataset import build_rows, index_series, rows_from_csv, rows_to_csv
from prediction.evaluate import evaluate_task
from prediction.features import FEATURE_NAMES, LeakageError, validate_no_leakage
from prediction.gate import evaluate_label_gate
from prediction.labels import make_labels
from prediction.metrics import average_precision, best_f1_threshold, roc_auc
from prediction.records import PredictionRow, issue_time_for
from prediction.splits import assign_split, count_positive_events

THRESHOLDS = {
    "montford": StationThresholds(54005, "montford", "Severn at Montford",
                                  220.0, 304.525, 153.0),
    "buildwas": StationThresholds(54095, "buildwas", "Severn at Buildwas",
                                  285.0, 380.733, 208.9),
    "bewdley": StationThresholds(54001, "bewdley", "Severn at Bewdley",
                                 420.0, 341.471, 207.0),
    "saxons_lode": StationThresholds(54032, "saxons_lode",
                                     "Severn at Saxons Lode", 340.0, None, 298.0),
    "haw_bridge": StationThresholds(54057, "haw_bridge",
                                    "Severn at Haw Bridge", 460.0, 495.0, 387.0),
}


def test_label_definitions_pair_series_and_thresholds():
    labels, ratios = make_labels(
        {"flow_max_daily": 350.0, "flow_mean_daily": 200.0},
        THRESHOLDS["bewdley"])
    assert labels == {"primary": 1, "bankfull": 0, "qmed": 1, "q05": 0}
    assert ratios["primary"] == pytest.approx(350.0 / 341.471)
    # Saxons Lode: no QMED published -> qmed label missing, never 0.
    labels, _ = make_labels(
        {"flow_max_daily": 100.0, "flow_mean_daily": 100.0},
        THRESHOLDS["saxons_lode"])
    assert labels["qmed"] is None and labels["primary"] == 0
    # Missing label-day value stays missing.
    labels, _ = make_labels({"flow_max_daily": None, "flow_mean_daily": 500.0},
                            THRESHOLDS["bewdley"])
    assert labels["primary"] is None and labels["q05"] == 1


def test_issue_time_is_start_of_label_water_day():
    assert issue_time_for(date(2024, 2, 1)).isoformat() == \
        "2024-02-02T09:00:00+00:00"


def test_validate_no_leakage():
    validate_no_leakage(date(2024, 2, 1), [date(2024, 1, 31), date(2024, 2, 1)])
    with pytest.raises(LeakageError):
        validate_no_leakage(date(2024, 2, 1), [date(2024, 2, 2)])


def _synthetic_series(start=date(2010, 1, 1), days=4100):
    """Deterministic rising/falling flow for every station/series."""
    records = {}
    for station_key in THRESHOLDS:
        for series, base in (("flow_mean_daily", 80.0),
                             ("flow_max_daily", 100.0),
                             ("level_max_daily", 2.0)):
            series_records = []
            for offset in range(days):
                day = start + timedelta(days=offset)
                wave = 1.0 + 2.5 * max(0.0, math.sin(offset / 37.0)) ** 3
                value = base * wave if series != "level_max_daily" else base * wave ** 0.5
                series_records.append(DailyRecord(
                    station_key=station_key, series=series, water_day=day,
                    value=value, unit="m3/s", quality="Good",
                    completeness="Complete"))
            records[(station_key, series)] = series_records
    return index_series(records)


def test_build_rows_features_use_only_past_and_splits_embargo():
    series = _synthetic_series()
    rows, drops = build_rows(series, THRESHOLDS,
                             start_label_day=date(2010, 2, 1),
                             end_label_day=date(2020, 12, 31))
    assert rows and not drops
    assert all(set(row.features) == set(FEATURE_NAMES) for row in rows[:5])
    assert assign_split(date(2015, 9, 25)) == "embargo_excluded"
    assert assign_split(date(2015, 10, 1)) == "validation"
    assert assign_split(date(2019, 10, 1)) == "test"
    # Changing the label day's flow must not change features.
    label_day = date(2018, 6, 15)
    before = [r for r in rows if r.label_day == label_day
              and r.station_key == "bewdley"][0]
    series[("bewdley", "flow_max_daily")][label_day] = DailyRecord(
        station_key="bewdley", series="flow_max_daily", water_day=label_day,
        value=9999.0, unit="m3/s", quality="Good", completeness="Complete")
    rebuilt, _ = build_rows(series, THRESHOLDS, start_label_day=label_day,
                            end_label_day=label_day)
    after = [r for r in rebuilt if r.station_key == "bewdley"][0]
    assert after.features == before.features
    assert after.labels["primary"] == 1


def test_baselines_and_upstream_fallback():
    features = {name: 0.0 for name in FEATURE_NAMES}
    features["log_flow_max_over_primary"] = math.log(1.2)
    features["log_flow_mean_over_q05"] = math.log(0.9)
    features["log_upstream_flow_max_over_primary"] = None
    row = PredictionRow("montford", date(2024, 2, 1), features,
                        {"primary": 1, "q05": 0})
    assert persistence_score(row, "primary") == pytest.approx(1.2)
    score, fallback = upstream_score(row, "primary")
    assert fallback and score == pytest.approx(1.2)


def test_metrics_known_values():
    assert average_precision([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1]) == \
        pytest.approx((0.5 * 1.0) + (0.5 * 2 / 3))
    assert roc_auc([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1]) == pytest.approx(0.75)
    threshold = best_f1_threshold([1, 1, 0, 0], [0.9, 0.6, 0.4, 0.1])
    assert threshold == 0.6


def test_gate_flags_sparse_and_blocks_without_train_positives():
    rows = []
    for split, label_day, positives in (
            ("train", date(2014, 1, 1), 30),
            ("validation", date(2016, 1, 1), 5),
            ("test", date(2020, 1, 1), 2)):
        for index in range(100):
            rows.append(PredictionRow(
                "bewdley", label_day - timedelta(days=1),
                {name: 0.0 for name in FEATURE_NAMES},
                {"primary": 1 if index < positives else 0}, split=split))
    gate = evaluate_label_gate(rows, "primary")
    assert gate.feasible
    assert any("test positives" in warning for warning in gate.warnings)
    no_validation = [r for r in rows if r.split != "validation"] + [
        PredictionRow("bewdley", date(2015, 12, 31),
                      {name: 0.0 for name in FEATURE_NAMES},
                      {"primary": 0}, split="validation")]
    gate = evaluate_label_gate(no_validation, "primary")
    assert gate.feasible  # train positives exist
    assert any("0.5 fallback" in warning for warning in gate.warnings)
    no_train = [PredictionRow(
        "bewdley", date(2014, 1, 1), {name: 0.0 for name in FEATURE_NAMES},
        {"primary": 0}, split="train")]
    assert not evaluate_label_gate(no_train, "primary").feasible


def test_count_positive_events_blocks_clusters():
    rows = []
    for offset in (0, 1, 2, 40, 41, 100):
        rows.append(PredictionRow(
            "bewdley", date(2020, 1, 1) + timedelta(days=offset),
            {name: 0.0 for name in FEATURE_NAMES}, {"primary": 1},
            split="test"))
    assert count_positive_events(rows, "primary") == 3


def test_evaluate_task_end_to_end_on_synthetic_rows():
    series = _synthetic_series(start=date(2008, 1, 1), days=6000)
    rows, _ = build_rows(series, THRESHOLDS,
                         start_label_day=date(2008, 2, 1),
                         end_label_day=date(2024, 6, 1))
    result = evaluate_task(rows, "q05")
    assert result["gate"]["feasible"]
    assert result["model_backend"] in (
        "sklearn_logistic_regression",
        "numpy_newton_logistic_regression")
    assert set(result["model_backends"]) == {
        "ml_logistic", "ml_gradient_boosting"}
    assert result["test"]["ml_gradient_boosting"][
        "average_precision"] is not None
    assert result["calibration"]["models"]["ml_logistic"][
        "test_raw"]["reliability_bins"]
    assert result["operating_points"]["ml_logistic"]["points"]
    assert result["event_blocked_test"]["n_events"] >= 0
    assert set(result["station_held_out"]["stations"]) == set(THRESHOLDS)
    assert result["test"]["ml_logistic"]["average_precision"] is not None
    assert set(result["test_by_station"]) == set(THRESHOLDS)
    assert result["counts"]["test"]["positives"] > 0


def test_dataset_csv_roundtrip(tmp_path):
    series = _synthetic_series(days=120)
    rows, _ = build_rows(series, THRESHOLDS,
                         start_label_day=date(2010, 2, 1),
                         end_label_day=date(2010, 3, 1))
    path = tmp_path / "dataset.csv"
    rows_to_csv(rows, path)
    restored = rows_from_csv(path)
    assert len(restored) == len(rows)
    assert restored[0].labels == rows[0].labels
    assert restored[0].station_key == rows[0].station_key
