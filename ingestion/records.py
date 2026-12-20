"""Typed records produced by the Severn source clients.

Records keep provenance and quality fields explicit.  Missing values
are ``None`` and are never coerced to zero.  ``data_mode`` follows
``common.events.DataMode``: freshly fetched near-real-time readings may
be ``live``/``delayed``; anything fetched for a past period is
``historical_replay`` and must never be relabelled live.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable, Mapping

from common.events import DataMode


@dataclass(frozen=True)
class Provenance:
    source: str
    source_url: str
    fetched_at: datetime
    licence_note: str
    from_cache: bool = False
    response_sha256: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "source_url": self.source_url,
            "fetched_at": self.fetched_at.isoformat(),
            "licence_note": self.licence_note,
            "from_cache": self.from_cache,
            "response_sha256": self.response_sha256,
        }


@dataclass(frozen=True)
class StationRecord:
    station_id: str
    name: str
    river_name: str | None
    latitude: float | None
    longitude: float | None
    status: str | None
    measures: tuple[Mapping[str, Any], ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)
    provenance: Provenance | None = None


@dataclass(frozen=True)
class ReadingRecord:
    """One EA real-time (typically 15-minute) reading."""

    station_id: str
    measure_id: str
    parameter: str            # "level" | "flow" | "rainfall" | ...
    qualifier: str
    unit: str                 # e.g. "mASD", "m3/s", "mm"
    observed_at: datetime     # timezone-aware (EA returns UTC 'Z')
    value: float | None
    quality: str = "not_reported"   # real-time API reports no quality flag
    data_mode: DataMode = DataMode.DELAYED
    provenance: Provenance | None = None

    @property
    def dedupe_key(self) -> tuple[str, str, str]:
        return (self.station_id, self.measure_id, self.observed_at.isoformat())


@dataclass(frozen=True)
class DailyRecord:
    """One daily value (EA Hydrology qualified series or NRFA series).

    ``water_day`` is the UK water day the value summarises: 09:00 GMT on
    ``water_day`` to 08:59 GMT the next day for gauged daily flow.
    ``observed_at`` is the timestamp the source attaches (for EA daily
    max/min it is when the extreme occurred; for daily mean it is
    09:00 on ``water_day``).  ``quality``/``completeness`` are the
    source flags verbatim (``Good``/``Estimated``/``Suspect``/
    ``Unchecked``/``Missing`` and ``Complete``/``Incomplete`` for EA
    Hydrology; NRFA flags are carried in ``quality`` when present).
    """

    station_key: str
    series: str               # e.g. "flow_mean_daily", "gdf", "cdr"
    water_day: date
    value: float | None
    unit: str
    quality: str = "not_reported"
    completeness: str = "not_reported"
    observed_at: datetime | None = None
    data_mode: DataMode = DataMode.HISTORICAL_REPLAY
    provenance: Provenance | None = None

    @property
    def dedupe_key(self) -> tuple[str, str, str]:
        return (self.station_key, self.series, self.water_day.isoformat())


@dataclass(frozen=True)
class FloodWarningRecord:
    warning_id: str
    flood_area_id: str
    description: str
    severity: str
    severity_level: int | None
    is_tidal: bool | None
    river_or_sea: str | None
    county: str | None
    message: str | None
    time_raised_raw: str | None
    time_severity_changed_raw: str | None
    time_message_changed_raw: str | None
    # EA warning timestamps are naive; they are interpreted as UTC and
    # the assumption is flagged rather than hidden.
    observed_at: datetime | None = None
    published_at: datetime | None = None
    timezone_assumed: str = "UTC (source timestamps are naive)"
    provenance: Provenance | None = None


@dataclass(frozen=True)
class FloodAreaRecord:
    flood_area_id: str
    label: str
    river_or_sea: str | None
    county: str | None
    description: str | None
    latitude: float | None
    longitude: float | None
    polygon_url: str | None
    provenance: Provenance | None = None

    @property
    def is_tidal_estuary(self) -> bool:
        return bool(self.river_or_sea) and "estuary" in self.river_or_sea.lower()


def dedupe_records(records: Iterable[Any]) -> tuple[list[Any], int]:
    """Deduplicate by ``dedupe_key`` keeping the first occurrence.

    Returns ``(unique_records, duplicate_count)``.  Order is preserved
    so replay of the same payload is deterministic.
    """
    seen: set[Any] = set()
    unique: list[Any] = []
    duplicates = 0
    for record in records:
        key = record.dedupe_key
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(record)
    return unique, duplicates
