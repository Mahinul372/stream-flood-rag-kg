"""Leakage-safe feature construction.

Hard rule: a feature row for issue time ``t`` may use only records with
``available_at <= t`` (which, by record validation, implies
``observed_at <= t``).  Every record actually used is listed in the row's
provenance, and :func:`validate_no_leakage` re-checks that provenance so a
hand-assembled or future-edited row cannot slip future data past review.
Missing inputs produce ``None`` features -- never zeros, which would be
indistinguishable from real dry/below-danger readings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable, Mapping, Sequence

from .records import RainfallObservation, StationObservation, require_aware


class LeakageError(ValueError):
    """Raised when a feature row used data unavailable at issue time."""


class NoAvailableObservationError(ValueError):
    """Raised when no station observation was available by issue time."""


@dataclass(frozen=True)
class ProvenanceEntry:
    kind: str  # "station_observation" | "rainfall_observation"
    station_id: str
    observed_at: datetime
    available_at: datetime


@dataclass(frozen=True)
class FeatureRow:
    station_id: str
    issue_time: datetime
    features: Mapping[str, float | None]
    provenance: tuple[ProvenanceEntry, ...] = ()

    def __post_init__(self) -> None:
        require_aware(self.issue_time, "issue_time")
        object.__setattr__(self, "features", dict(self.features))

    def feature_names(self) -> tuple[str, ...]:
        return tuple(self.features.keys())


@dataclass(frozen=True)
class FeatureConfig:
    """Windows/lags are configuration, not findings; justify per experiment."""

    rainfall_windows_days: tuple[int, ...] = (1, 3, 7, 14, 30)
    level_lags_hours: tuple[float, ...] = (3.0, 24.0)
    # A lagged level is the latest observation at or before issue-lag, but no
    # older than this tolerance before that target; otherwise the change
    # feature is None rather than a stale comparison.
    lag_tolerance_hours: float = 3.0

    def __post_init__(self) -> None:
        if any(w <= 0 for w in self.rainfall_windows_days):
            raise ValueError("rainfall windows must be positive days")
        if len(set(self.rainfall_windows_days)) != len(self.rainfall_windows_days):
            raise ValueError("rainfall windows must be unique")
        if any(lag <= 0 for lag in self.level_lags_hours):
            raise ValueError("level lags must be positive hours")
        if self.lag_tolerance_hours < 0:
            raise ValueError("lag_tolerance_hours must be >= 0")


DEFAULT_FEATURE_CONFIG = FeatureConfig()


def _available_station_observations(
    observations: Iterable[StationObservation], station_id: str, issue_time: datetime
) -> list[StationObservation]:
    usable = [
        o for o in observations
        if o.station_id == station_id
        and o.available_at <= issue_time
        and o.observed_at <= issue_time
    ]
    usable.sort(key=lambda o: (o.observed_at, o.available_at))
    return usable


def build_features(
    *,
    station_id: str,
    issue_time: datetime,
    observations: Iterable[StationObservation],
    rainfall: Iterable[RainfallObservation] = (),
    config: FeatureConfig = DEFAULT_FEATURE_CONFIG,
    expected_datum: str | None = None,
) -> FeatureRow:
    """Build one feature row from data available at ``issue_time`` only."""

    require_aware(issue_time, "issue_time")
    usable = _available_station_observations(observations, station_id, issue_time)
    if expected_datum is not None:
        usable = [o for o in usable if o.datum == expected_datum]
    if not usable:
        raise NoAvailableObservationError(
            f"no observation for {station_id!r} available at or before "
            f"{issue_time.isoformat()}"
        )
    current = usable[-1]
    provenance: list[ProvenanceEntry] = [
        ProvenanceEntry("station_observation", current.station_id,
                        current.observed_at, current.available_at)
    ]
    features: dict[str, float | None] = {
        "water_level_m": current.water_level_m,
        "danger_level_m": current.danger_level_m,
        # Positive = metres still below danger; negative = above danger.
        "distance_to_danger_m": current.distance_to_danger_m,
        "level_minus_danger_m": current.water_level_m - current.danger_level_m,
        "currently_at_or_above_danger": 1.0 if current.at_or_above_danger else 0.0,
        "hours_since_current_observation": (
            issue_time - current.observed_at
        ).total_seconds() / 3600.0,
    }

    # Level changes / rates over configured lags.
    for lag in config.level_lags_hours:
        target = issue_time - timedelta(hours=lag)
        earliest = target - timedelta(hours=config.lag_tolerance_hours)
        past = [o for o in usable if earliest <= o.observed_at <= target]
        key = f"{lag:g}h"
        if not past:
            features[f"level_change_{key}_m"] = None
            features[f"level_rate_{key}_m_per_hour"] = None
            continue
        reference = past[-1]
        elapsed_hours = (current.observed_at - reference.observed_at).total_seconds() / 3600.0
        change = current.water_level_m - reference.water_level_m
        features[f"level_change_{key}_m"] = change
        features[f"level_rate_{key}_m_per_hour"] = (
            change / elapsed_hours if elapsed_hours > 0 else None
        )
        provenance.append(
            ProvenanceEntry("station_observation", reference.station_id,
                            reference.observed_at, reference.available_at)
        )

    # Antecedent rainfall accumulations ending at issue time.  A period is
    # included only if it lies fully inside the window and was available by
    # issue time; straddling/late periods are excluded and reflected in the
    # coverage feature instead of being silently prorated.
    usable_rain = [
        r for r in rainfall
        if r.station_id == station_id
        and r.available_at <= issue_time
        and r.period_end <= issue_time
    ]
    usable_rain.sort(key=lambda r: (r.period_start, r.period_end))
    for previous, following in zip(usable_rain, usable_rain[1:]):
        if following.period_start < previous.period_end:
            raise ValueError(
                "overlapping rainfall periods for "
                f"{station_id!r}: {previous.period_start.isoformat()}.."
                f"{previous.period_end.isoformat()} and "
                f"{following.period_start.isoformat()}..{following.period_end.isoformat()}; "
                "resolve upstream to avoid double-counting accumulation"
            )
    for window_days in config.rainfall_windows_days:
        window_start = issue_time - timedelta(days=window_days)
        included = [
            r for r in usable_rain
            if r.period_start >= window_start and r.period_end <= issue_time
        ]
        if not included:
            features[f"rainfall_{window_days}d_mm"] = None
            features[f"rainfall_{window_days}d_coverage"] = 0.0
            continue
        features[f"rainfall_{window_days}d_mm"] = sum(r.accumulation_mm for r in included)
        covered_seconds = sum(
            (r.period_end - r.period_start).total_seconds() for r in included
        )
        features[f"rainfall_{window_days}d_coverage"] = min(
            1.0, covered_seconds / (window_days * 86400.0)
        )
        provenance.extend(
            ProvenanceEntry("rainfall_observation", r.station_id,
                            r.observed_at, r.available_at)
            for r in included
        )

    # Calendar features in the issue timestamp's own timezone (the caller
    # owns timezone conversion; nothing is assumed here).
    day_of_year = issue_time.timetuple().tm_yday
    hour_fraction = (
        issue_time.hour + issue_time.minute / 60.0 + issue_time.second / 3600.0
    )
    features.update(
        {
            "calendar_month": float(issue_time.month),
            "calendar_day_of_year": float(day_of_year),
            "calendar_day_of_year_sin": math.sin(2 * math.pi * day_of_year / 365.25),
            "calendar_day_of_year_cos": math.cos(2 * math.pi * day_of_year / 365.25),
            "calendar_hour": hour_fraction,
            "calendar_hour_sin": math.sin(2 * math.pi * hour_fraction / 24.0),
            "calendar_hour_cos": math.cos(2 * math.pi * hour_fraction / 24.0),
        }
    )

    # Deduplicate provenance while preserving order.
    seen: set[ProvenanceEntry] = set()
    unique_provenance = []
    for entry in provenance:
        if entry not in seen:
            seen.add(entry)
            unique_provenance.append(entry)

    row = FeatureRow(
        station_id=station_id,
        issue_time=issue_time,
        features=features,
        provenance=tuple(unique_provenance),
    )
    validate_no_leakage(row)
    return row


def validate_no_leakage(row: FeatureRow) -> None:
    """Raise :class:`LeakageError` if any provenance postdates issue time."""

    offenders = [
        entry for entry in row.provenance
        if entry.available_at > row.issue_time or entry.observed_at > row.issue_time
    ]
    if offenders:
        details = "; ".join(
            f"{e.kind} observed {e.observed_at.isoformat()} "
            f"available {e.available_at.isoformat()}"
            for e in offenders
        )
        raise LeakageError(
            f"feature row for {row.station_id!r} at {row.issue_time.isoformat()} "
            f"used data unavailable at issue time: {details}"
        )


def rows_to_matrix(
    rows: Sequence[FeatureRow], feature_names: Sequence[str]
) -> list[list[float | None]]:
    """Feature matrix in a fixed column order; ``None`` stays ``None``.

    Imputation is a modelling decision (the sklearn adapter imputes inside
    its pipeline, fitted on training data only), so it is not done here.
    """

    if not feature_names:
        raise ValueError("feature_names must be non-empty")
    matrix: list[list[float | None]] = []
    for row in rows:
        validate_no_leakage(row)
        missing = [name for name in feature_names if name not in row.features]
        if missing:
            raise ValueError(
                f"feature row for {row.station_id!r} at {row.issue_time.isoformat()} "
                f"lacks features {missing}"
            )
        matrix.append([row.features[name] for name in feature_names])
    return matrix
