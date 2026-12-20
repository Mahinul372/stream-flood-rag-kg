"""Typed records for the (currently data-gated) 24-hour prediction task.

No record type here asserts that real FFWC/NASA data exist in this
repository.  Callers supply records only after the Phase 1 access gates in
``DATA_AUDIT.md`` pass.  Synthetic records in unit tests are fixtures for
software verification only and must never support research claims.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping


def require_aware(value: datetime, name: str) -> datetime:
    """Return ``value`` if timezone-aware, else raise ``ValueError``.

    Naive timestamps are rejected rather than guessed: the audit could not
    verify the FFWC timezone, and silently assuming one would corrupt the
    issue/target alignment and rainfall latency checks.
    """

    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware; naive timestamps are not guessed")
    return value


def _finite(value: float, name: str) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return value


def _non_empty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


@dataclass(frozen=True)
class StationObservation:
    """One river-level observation with contemporaneous danger level.

    ``observed_at`` is when the level was measured; ``available_at`` is when
    this project could first have used it (ingestion/publication latency).
    ``danger_level_m`` must be the level in force at ``observed_at``, in the
    same ``datum`` as ``water_level_m`` (e.g. ``"mMSL"``); danger levels are
    not timeless constants (see DATA_AUDIT.md).
    """

    station_id: str
    observed_at: datetime
    available_at: datetime
    water_level_m: float
    danger_level_m: float
    datum: str
    source: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "station_id", _non_empty(self.station_id, "station_id"))
        object.__setattr__(self, "datum", _non_empty(self.datum, "datum"))
        require_aware(self.observed_at, "observed_at")
        require_aware(self.available_at, "available_at")
        if self.available_at < self.observed_at:
            raise ValueError("available_at must not precede observed_at")
        object.__setattr__(self, "water_level_m", _finite(self.water_level_m, "water_level_m"))
        object.__setattr__(self, "danger_level_m", _finite(self.danger_level_m, "danger_level_m"))

    @property
    def distance_to_danger_m(self) -> float:
        """Danger level minus water level; positive means below danger."""

        return self.danger_level_m - self.water_level_m

    @property
    def at_or_above_danger(self) -> bool:
        return self.water_level_m >= self.danger_level_m


@dataclass(frozen=True)
class RainfallObservation:
    """Rainfall accumulation over an explicit period for a station/area.

    ``accumulation_mm`` is already an accumulation (not a rate): converting
    e.g. IMERG mm/hr rates to mm is the ingestion layer's job and must be
    done with the product's documented scaling.  ``observed_at`` is the end
    of the accumulation period; ``available_at`` must include product
    latency (Early/Late/Final run) so replay cannot use future rainfall.
    """

    station_id: str
    period_start: datetime
    period_end: datetime
    available_at: datetime
    accumulation_mm: float
    source: str | None = None
    product: str | None = None
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "station_id", _non_empty(self.station_id, "station_id"))
        require_aware(self.period_start, "period_start")
        require_aware(self.period_end, "period_end")
        require_aware(self.available_at, "available_at")
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        if self.available_at < self.period_end:
            raise ValueError("available_at must not precede period_end")
        accumulation = _finite(self.accumulation_mm, "accumulation_mm")
        if accumulation < 0:
            raise ValueError("accumulation_mm must be >= 0")
        object.__setattr__(self, "accumulation_mm", accumulation)
        object.__setattr__(self, "metadata", dict(self.metadata))

    @property
    def observed_at(self) -> datetime:
        """End of the accumulation period (when the rainfall was observed)."""

        return self.period_end

    @property
    def period_hours(self) -> float:
        return (self.period_end - self.period_start).total_seconds() / 3600.0


# Backwards-friendly alias: a rainfall record *is* the raw material for
# antecedent-accumulation features; it is not itself a built feature row.
RainfallFeatureRecord = RainfallObservation
