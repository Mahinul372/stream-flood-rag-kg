"""Live serving tests: artifact, parity, leakage, insufficient data.

Synthetic series here are unit-test fixtures only, never presented as
EA/NRFA observations.  The committed artifact is loaded for real so a
stale/invalid export fails the suite.
"""

import math
from datetime import date, datetime, timedelta, timezone

import pytest

from dashboard.view_models import build_prediction_view
from ingestion.records import DailyRecord, Provenance, ReadingRecord
from prediction.features import LeakageError, build_features
from prediction.model import LogisticModel
from prediction.records import PredictionRow
from prediction.serving import (
    aggregate_realtime_flow,
    artifact_from_dict,
    current_water_day,
    load_artifact,
    serve_from_daily_series,
    warehouse_daily_series,
)

ISSUE = datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc)
FEATURE_DAY = date(2026, 12, 19)  # last complete water day at ISSUE
FETCHED = datetime(2026, 12, 20, 12, 59, tzinfo=timezone.utc)


def _daily(station, series, day, value, fetched=FETCHED):
    return DailyRecord(
        station_key=station, series=series, water_day=day, value=value,
        unit="m3/s", quality="Good", completeness="Complete",
        provenance=Provenance(
            source="synthetic-unit-test", source_url="synthetic",
            fetched_at=fetched, licence_note="synthetic"))


def _series(days=12, end=FEATURE_DAY, flow=120.0):
    series = {}
    for station, base in (("bewdley", flow), ("buildwas", flow * 0.9)):
        for name, factor in (("flow_mean_daily", 1.0),
                             ("flow_max_daily", 1.2),
                             ("level_max_daily", 0.01)):
            series[(station, name)] = {
                end - timedelta(days=offset): _daily(
                    station, name, end - timedelta(days=offset),
                    base * factor * (1.0 + 0.01 * offset))
                for offset in range(days)}
    return series


def test_committed_artifact_loads_and_is_deterministic():
    artifact = load_artifact()
    assert artifact.model_version == "severn-primary-logistic-1.0.0"
    assert 0.0 < artifact.threshold_calibrated < 1.0
    features = {name: 0.0 for name in artifact.feature_names}
    first = artifact.predict(features)
    assert first == artifact.predict(features)
    assert all(0.0 <= p <= 1.0 for p in first)
    # High-flow features must score far above low-flow features.
    high = dict(features, log_flow_mean_over_q05=1.0,
                log_flow_mean_over_primary=1.0,
                log_flow_max_over_primary=1.0,
                log_flow_mean_3d_over_q05=1.0)
    assert artifact.predict(high)[1] > artifact.predict(features)[1]


def test_artifact_rejects_feature_order_mismatch():
    payload = dict(load_artifact().raw)
    payload["feature_names"] = list(reversed(payload["feature_names"]))
    with pytest.raises(ValueError, match="feature order"):
        artifact_from_dict(payload)


def test_serving_feature_parity_with_training_builder():
    artifact = load_artifact()
    series = _series()
    result = serve_from_daily_series(
        artifact, series, station_key="bewdley", issue_time=ISSUE,
        source="synthetic-unit-test")
    assert result.served
    expected = build_features(
        series, station_key="bewdley", upstream_key="buildwas",
        feature_day=FEATURE_DAY, thresholds=artifact.thresholds)
    assert result.features == expected
    # Artifact math matches the training LogisticModel on the same row.
    model = LogisticModel(
        backend="artifact", feature_names=artifact.feature_names,
        medians=list(artifact.medians), means=list(artifact.means),
        scales=list(artifact.scales), weights=list(artifact.weights),
        intercept=artifact.intercept)
    row = PredictionRow("bewdley", FEATURE_DAY, expected, {"primary": None})
    assert model.predict_proba([row])[0] == pytest.approx(
        result.raw_score, rel=1e-12)
    assert result.label_day == date(2026, 12, 20)
    assert result.operating_threshold == artifact.threshold_calibrated
    assert result.availability  # per-input availability recorded
    assert all(a.available_at <= ISSUE for a in result.availability)


def test_leakage_future_water_day_rejected():
    series = _series()
    series[("bewdley", "flow_mean_daily")][date(2026, 12, 20)] = _daily(
        "bewdley", "flow_mean_daily", date(2026, 12, 20), 999.0)
    with pytest.raises(LeakageError, match="after feature day"):
        serve_from_daily_series(
            load_artifact(), series, station_key="bewdley",
            issue_time=ISSUE, source="synthetic-unit-test")


def test_leakage_input_available_after_issue_rejected():
    series = _series()
    series[("bewdley", "flow_max_daily")][FEATURE_DAY] = _daily(
        "bewdley", "flow_max_daily", FEATURE_DAY, 150.0,
        fetched=ISSUE + timedelta(hours=1))
    with pytest.raises(LeakageError, match="after issue"):
        serve_from_daily_series(
            load_artifact(), series, station_key="bewdley",
            issue_time=ISSUE, source="synthetic-unit-test")


def test_insufficient_data_missing_core_input():
    series = _series()
    del series[("bewdley", "flow_max_daily")][FEATURE_DAY]
    result = serve_from_daily_series(
        load_artifact(), series, station_key="bewdley",
        issue_time=ISSUE, source="ea_hydrology")
    assert result.status == "insufficient_data"
    assert result.probability is None
    assert any("flow_max_daily" in r and "2026-12-19" in r
               for r in result.reasons)


def test_insufficient_data_stale_label_day_never_live():
    result = serve_from_daily_series(
        load_artifact(), _series(end=date(2026, 11, 9)),
        station_key="bewdley", issue_time=ISSUE,
        source="ea_hydrology", feature_day=date(2026, 11, 9))
    assert result.status == "insufficient_data"
    assert result.probability is None
    assert any("in the past" in r for r in result.reasons)


def test_current_water_day_boundary():
    assert current_water_day(
        datetime(2026, 12, 20, 8, 59, tzinfo=timezone.utc)) == date(2026, 12, 19)
    assert current_water_day(
        datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)) == date(2026, 12, 20)


def _readings(day, count=96, value=100.0, parameter="flow", unit="m3/s"):
    start = datetime(day.year, day.month, day.day, 9, 0,
                     tzinfo=timezone.utc)
    return [ReadingRecord(
        station_id="2001", measure_id="synthetic", parameter=parameter,
        qualifier="", unit=unit,
        observed_at=start + timedelta(minutes=15 * i),
        value=value + i * 0.1) for i in range(count)]


def test_realtime_aggregation_complete_days_only_and_coverage_gate():
    readings = (_readings(FEATURE_DAY) + _readings(date(2026, 12, 18), 40)
                + _readings(date(2026, 12, 20))  # partial current day
                + _readings(FEATURE_DAY, parameter="level", unit="mASD"))
    series, notes = aggregate_realtime_flow(
        readings, station_key="bewdley", issue_time=ISSUE)
    mean = series[("bewdley", "flow_mean_daily")]
    assert set(mean) == {FEATURE_DAY, date(2026, 12, 18)}
    assert mean[FEATURE_DAY].value == pytest.approx(
        sum(100.0 + i * 0.1 for i in range(96)) / 96)
    assert series[("bewdley", "flow_max_daily")][FEATURE_DAY].value == \
        pytest.approx(100.0 + 95 * 0.1)
    # 40/96 coverage: missing, never a partial aggregate.
    assert mean[date(2026, 12, 18)].value is None
    assert any("coverage" in note for note in notes)
    # Level readings never enter the flow series (datum mismatch).
    assert ("bewdley", "level_max_daily") not in series


def test_warehouse_adapter_coverage_gate_and_station_mapping():
    rows = [
        {"station_id": "2001", "water_day": FEATURE_DAY,
         "observation_count": 96, "mean_flow_m3s": 120.0,
         "max_flow_m3s": 150.0},
        {"station_id": "2001", "water_day": date(2026, 12, 18),
         "observation_count": 10, "mean_flow_m3s": 110.0,
         "max_flow_m3s": 130.0},
        {"station_id": "9999", "water_day": FEATURE_DAY,
         "observation_count": 96, "mean_flow_m3s": 1.0,
         "max_flow_m3s": 1.0},
    ]
    series = warehouse_daily_series(rows, fetched_at=FETCHED)
    assert series[("bewdley", "flow_mean_daily")][FEATURE_DAY].value == 120.0
    assert series[("bewdley", "flow_mean_daily")][
        date(2026, 12, 18)].value is None


def test_dashboard_prediction_view_served_and_insufficient():
    served = build_prediction_view({
        "status": "served",
        "task": "next_water_day_primary_bankfull_qmed_exceedance",
        "station_name": "Bewdley", "probability_calibrated": 0.42,
        "raw_score": 0.95, "operating_threshold_calibrated": 0.37,
        "above_operating_threshold": True,
        "model_version": "severn-primary-logistic-1.0.0",
        "source": "ea_realtime", "feature_day": "2026-12-19",
        "label_day": "2026-12-20",
    }, gated=False)
    assert served.available and served.probability == 0.42
    assert served.operating_threshold == 0.37
    assert served.above_operating_threshold is True

    insufficient = build_prediction_view({
        "status": "insufficient_data",
        "task": "next_water_day_primary_bankfull_qmed_exceedance",
        "station_name": "Haw Bridge", "source": "ea_realtime",
        "feature_day": "2026-12-19", "label_day": "2026-12-20",
        "reasons": ["Core input flow_mean_daily is missing."],
        "probability_calibrated": 0.99,  # must be discarded
    }, gated=False)
    assert not insufficient.available
    assert insufficient.probability is None
    assert "Insufficient data" in insufficient.reason
    assert insufficient.blockers
    assert math.isfinite(served.probability)
