"""Build prediction rows from EA Hydrology daily series + NRFA thresholds."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Mapping

from ingestion.nrfa import StationThresholds
from ingestion.records import DailyRecord
from ingestion.severn import SEVERN_STATIONS
from prediction.features import SeriesMap, build_features
from prediction.labels import make_labels
from prediction.records import PredictionRow
from prediction.splits import assign_split


def index_series(
    records_by_station_series: Mapping[tuple[str, str], list[DailyRecord]],
) -> dict[tuple[str, str], dict[date, DailyRecord]]:
    return {
        key: {record.water_day: record for record in records}
        for key, records in records_by_station_series.items()
    }


def _label_day_value(series: SeriesMap, station_key: str, name: str,
                     day: date) -> float | None:
    record = series.get((station_key, name), {}).get(day)
    if record is None or record.value is None:
        return None
    if record.quality in ("Missing", "Suspect"):
        return None
    return record.value


def build_rows(
    series: SeriesMap,
    thresholds: Mapping[str, StationThresholds],
    *,
    start_label_day: date,
    end_label_day: date,
) -> tuple[list[PredictionRow], Counter]:
    """Rows for label days in [start, end]; returns (rows, drop counts).

    A row is dropped only when core features are missing or *every*
    label is missing.  Per-label missingness (e.g. no published QMED
    at Saxons Lode, or a missing daily-max value) is kept as ``None``
    and handled per task at evaluation time.
    """
    rows: list[PredictionRow] = []
    drops: Counter = Counter()
    label_day = start_label_day
    while label_day <= end_label_day:
        feature_day = label_day - timedelta(days=1)
        for station in SEVERN_STATIONS:
            if station.key not in thresholds:
                drops[f"no_thresholds:{station.key}"] += 1
                continue
            features = build_features(
                series, station_key=station.key,
                upstream_key=station.upstream_key,
                feature_day=feature_day, thresholds=thresholds)
            if features is None:
                drops[f"missing_core_features:{station.key}"] += 1
                continue
            label_values = {
                name: _label_day_value(series, station.key, name, label_day)
                for name in ("flow_max_daily", "flow_mean_daily")
            }
            labels, ratios = make_labels(label_values, thresholds[station.key])
            if all(value is None for value in labels.values()):
                drops[f"all_labels_missing:{station.key}"] += 1
                continue
            rows.append(PredictionRow(
                station_key=station.key,
                feature_day=feature_day,
                features=features,
                labels=labels,
                target_ratios=ratios,
                split=assign_split(label_day),
            ))
        label_day += timedelta(days=1)
    rows.sort(key=lambda r: (r.label_day, r.station_key))
    return rows, drops


def summarise_rows(rows: list[PredictionRow]) -> dict:
    """Counts and positives by split and station, per label."""
    from prediction.labels import LABEL_NAMES
    from prediction.splits import SPLIT_NAMES, count_positive_events

    summary: dict = {"rows_total": len(rows), "by_split": {}, "by_station": {}}
    for split in (*SPLIT_NAMES, "embargo_excluded"):
        subset = [r for r in rows if r.split == split]
        summary["by_split"][split] = {
            "rows": len(subset),
            "label_day_min": min((r.label_day.isoformat() for r in subset),
                                 default=None),
            "label_day_max": max((r.label_day.isoformat() for r in subset),
                                 default=None),
            "positives": {
                label: sum(1 for r in subset if r.labels.get(label) == 1)
                for label in LABEL_NAMES
            },
            "labelled": {
                label: sum(1 for r in subset if r.labels.get(label) is not None)
                for label in LABEL_NAMES
            },
            "positive_events": {
                label: count_positive_events(subset, label)
                for label in LABEL_NAMES
            },
        }
    for station in SEVERN_STATIONS:
        subset = [r for r in rows if r.station_key == station.key]
        summary["by_station"][station.key] = {
            "rows": len(subset),
            "positives_by_split": {
                split: {
                    label: sum(1 for r in subset
                               if r.split == split and r.labels.get(label) == 1)
                    for label in LABEL_NAMES
                }
                for split in SPLIT_NAMES
            },
        }
    return summary


def rows_to_csv(rows: list[PredictionRow], path) -> None:
    """Write derived features/labels/ratios only (no bulk raw series)."""
    import csv
    from pathlib import Path

    from prediction.features import FEATURE_NAMES
    from prediction.labels import LABEL_NAMES

    fieldnames = (
        ["station_key", "feature_day", "label_day", "issue_time_utc", "split"]
        + list(FEATURE_NAMES)
        + [f"label_{label}" for label in LABEL_NAMES]
        + [f"target_ratio_{label}" for label in LABEL_NAMES]
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            record = {
                "station_key": row.station_key,
                "feature_day": row.feature_day.isoformat(),
                "label_day": row.label_day.isoformat(),
                "issue_time_utc": row.issue_time.isoformat(),
                "split": row.split,
            }
            for name in FEATURE_NAMES:
                value = row.features.get(name)
                record[name] = "" if value is None else f"{value:.8g}"
            for label in LABEL_NAMES:
                value = row.labels.get(label)
                record[f"label_{label}"] = "" if value is None else value
                ratio = row.target_ratios.get(label)
                record[f"target_ratio_{label}"] = (
                    "" if ratio is None else f"{ratio:.8g}")
            writer.writerow(record)


def rows_from_csv(path) -> list[PredictionRow]:
    import csv
    from pathlib import Path

    from prediction.features import FEATURE_NAMES
    from prediction.labels import LABEL_NAMES

    rows = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            features = {
                name: (float(record[name]) if record[name] != "" else None)
                for name in FEATURE_NAMES
            }
            labels = {
                label: (int(record[f"label_{label}"])
                        if record[f"label_{label}"] != "" else None)
                for label in LABEL_NAMES
            }
            ratios = {
                label: (float(record[f"target_ratio_{label}"])
                        if record[f"target_ratio_{label}"] != "" else None)
                for label in LABEL_NAMES
            }
            rows.append(PredictionRow(
                station_key=record["station_key"],
                feature_day=date.fromisoformat(record["feature_day"]),
                features=features, labels=labels, target_ratios=ratios,
                split=record["split"],
            ))
    return rows
