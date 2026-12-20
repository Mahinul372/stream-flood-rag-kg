"""Leakage-safe features from complete water days up to feature day D.

Every feature uses water days ``<= D`` only; the label day is ``D+1``
(see ``records.py``).  Flows are normalised by the station's published
NRFA thresholds (primary threshold and Q05) so stations pool
sensibly.  Optional inputs (level, upstream station) become ``None``
with an explicit missing indicator -- never zero-filled here;
imputation, if any, is fit on the training split only in the model.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Mapping, Sequence

from ingestion.nrfa import StationThresholds
from ingestion.records import DailyRecord
from ingestion.severn import SEVERN_STATIONS

# Daily series keyed by (station_key, series) -> {water_day: record}
SeriesMap = Mapping[tuple[str, str], Mapping[date, DailyRecord]]

FEATURE_NAMES: tuple[str, ...] = (
    "log_flow_mean_over_q05",
    "log_flow_max_over_primary",
    "log_flow_mean_over_primary",
    "log_flow_mean_change_1d",
    "log_flow_mean_3d_over_q05",
    "log_flow_mean_7d_over_q05",
    "log_flow_max_3d_over_primary",
    "log_flow_max_7d_over_primary",
    "level_max_m",
    "level_max_change_1d_m",
    "level_missing",
    "log_upstream_flow_max_over_primary",
    "log_upstream_flow_mean_over_q05",
    "upstream_missing",
    "day_of_year_sin",
    "day_of_year_cos",
) + tuple(f"station_{station.key}" for station in SEVERN_STATIONS)


class LeakageError(ValueError):
    """A feature would use data from after the issue time."""


def _value(series: SeriesMap, station_key: str, name: str,
           day: date) -> float | None:
    record = series.get((station_key, name), {}).get(day)
    if record is None or record.value is None:
        return None
    if record.quality in ("Missing", "Suspect"):
        return None
    return record.value


def _window_values(series: SeriesMap, station_key: str, name: str,
                   end_day: date, days: int) -> list[float]:
    values = []
    for offset in range(days):
        value = _value(series, station_key, name, end_day - timedelta(days=offset))
        if value is not None:
            values.append(value)
    return values


def _log_ratio(value: float | None, denominator: float | None) -> float | None:
    if value is None or denominator is None or denominator <= 0 or value < 0:
        return None
    return math.log((value + 0.1) / denominator)


def build_features(
    series: SeriesMap,
    *,
    station_key: str,
    upstream_key: str | None,
    feature_day: date,
    thresholds: Mapping[str, StationThresholds],
) -> dict[str, float | None] | None:
    """Features for one station/day, or ``None`` if core inputs missing.

    Core inputs are the station's daily mean flow on D and D-1 and
    daily max flow on D.  Rolling means/maxes need at least 2 of 3
    and 5 of 7 days respectively, else they are ``None``.
    """
    own = thresholds[station_key]
    flow_mean = _value(series, station_key, "flow_mean_daily", feature_day)
    flow_mean_prev = _value(series, station_key, "flow_mean_daily",
                            feature_day - timedelta(days=1))
    flow_max = _value(series, station_key, "flow_max_daily", feature_day)
    if flow_mean is None or flow_mean_prev is None or flow_max is None:
        return None

    mean_3 = _window_values(series, station_key, "flow_mean_daily", feature_day, 3)
    mean_7 = _window_values(series, station_key, "flow_mean_daily", feature_day, 7)
    max_3 = _window_values(series, station_key, "flow_max_daily", feature_day, 3)
    max_7 = _window_values(series, station_key, "flow_max_daily", feature_day, 7)
    level = _value(series, station_key, "level_max_daily", feature_day)
    level_prev = _value(series, station_key, "level_max_daily",
                        feature_day - timedelta(days=1))

    upstream_max_ratio = upstream_mean_ratio = None
    upstream_missing = 1.0
    if upstream_key is not None and upstream_key in thresholds:
        upstream = thresholds[upstream_key]
        up_max = _value(series, upstream_key, "flow_max_daily", feature_day)
        up_mean = _value(series, upstream_key, "flow_mean_daily", feature_day)
        upstream_max_ratio = _log_ratio(up_max, upstream.primary_threshold)
        upstream_mean_ratio = _log_ratio(up_mean, upstream.q05_flow)
        upstream_missing = 0.0 if up_max is not None else 1.0

    day_of_year = feature_day.timetuple().tm_yday
    angle = 2.0 * math.pi * day_of_year / 365.25
    features: dict[str, float | None] = {
        "log_flow_mean_over_q05": _log_ratio(flow_mean, own.q05_flow),
        "log_flow_max_over_primary": _log_ratio(flow_max, own.primary_threshold),
        "log_flow_mean_over_primary": _log_ratio(flow_mean, own.primary_threshold),
        "log_flow_mean_change_1d": math.log((flow_mean + 0.1) / (flow_mean_prev + 0.1)),
        "log_flow_mean_3d_over_q05": (
            _log_ratio(sum(mean_3) / len(mean_3), own.q05_flow)
            if len(mean_3) >= 2 else None),
        "log_flow_mean_7d_over_q05": (
            _log_ratio(sum(mean_7) / len(mean_7), own.q05_flow)
            if len(mean_7) >= 5 else None),
        "log_flow_max_3d_over_primary": (
            _log_ratio(max(max_3), own.primary_threshold)
            if len(max_3) >= 2 else None),
        "log_flow_max_7d_over_primary": (
            _log_ratio(max(max_7), own.primary_threshold)
            if len(max_7) >= 5 else None),
        "level_max_m": level,
        "level_max_change_1d_m": (
            level - level_prev if level is not None and level_prev is not None
            else None),
        "level_missing": 1.0 if level is None else 0.0,
        "log_upstream_flow_max_over_primary": upstream_max_ratio,
        "log_upstream_flow_mean_over_q05": upstream_mean_ratio,
        "upstream_missing": upstream_missing,
        "day_of_year_sin": math.sin(angle),
        "day_of_year_cos": math.cos(angle),
    }
    for station in SEVERN_STATIONS:
        features[f"station_{station.key}"] = 1.0 if station.key == station_key else 0.0
    return features


def validate_no_leakage(feature_day: date, days_used: Sequence[date]) -> None:
    """Assert every input day is a complete water day at issue time."""
    for day in days_used:
        if day > feature_day:
            raise LeakageError(
                f"feature uses water day {day} after feature day {feature_day} "
                f"(label day is {feature_day + timedelta(days=1)})")
