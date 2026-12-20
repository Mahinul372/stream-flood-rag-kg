"""Pure-Python mirrors of the silver-layer validity rules.

These helpers let producers and unit tests reject bad records before they
reach PostgreSQL. They encode only rules grounded in DATA_AUDIT.md:
missing stays missing (never zero), coordinates are a provenanced pair,
rainfall is non-negative, datum/timezone are never assumed.
"""

from __future__ import annotations

from datetime import datetime

INGESTION_MODES = frozenset(
    {"live", "delayed", "historical_replay", "historical_backfill", "synthetic_test", "unknown"}
)
DATUMS = frozenset({"mMSL", "mPWD", "unknown"})
MISSING_MARKERS = frozenset({"", "-", "—", "null", "none", "n/a"})


def parse_optional_level(raw: str | None) -> float | None:
    """Parse a bulletin-style level; explicit missing markers become None."""
    if raw is None or raw.strip().lower() in MISSING_MARKERS:
        return None
    return float(raw.strip())


def validate_coordinates(
    latitude: float | None, longitude: float | None, evidence: str | None
) -> None:
    if (latitude is None) != (longitude is None):
        raise ValueError("latitude/longitude must be supplied as a pair or not at all")
    if latitude is None:
        return
    assert longitude is not None
    if not -90.0 <= latitude <= 90.0:
        raise ValueError(f"latitude out of range: {latitude}")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError(f"longitude out of range: {longitude}")
    if not evidence:
        raise ValueError("coordinates require provenance evidence; none may be guessed")


def validate_rainfall(accumulation_mm: float | None, rate_mm_per_hr: float | None) -> None:
    if accumulation_mm is None and rate_mm_per_hr is None:
        raise ValueError("rainfall observation needs accumulation and/or rate")
    for name, value in (("accumulation_mm", accumulation_mm),
                        ("rate_mm_per_hr", rate_mm_per_hr)):
        if value is not None and value < 0:
            raise ValueError(f"{name} must be non-negative: {value}")


def half_hourly_accumulation_mm(rate_mm_per_hr: float) -> float:
    """IMERG half-hourly rate -> accumulation (audit: rate x 0.5 hr)."""
    if rate_mm_per_hr < 0:
        raise ValueError("rate must be non-negative")
    return rate_mm_per_hr * 0.5


def validate_observation_times(
    observed_at: datetime, ingested_at: datetime, ingestion_mode: str
) -> None:
    if ingestion_mode not in INGESTION_MODES:
        raise ValueError(f"unknown ingestion_mode: {ingestion_mode!r}")
    if observed_at.tzinfo is None or ingested_at.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware; source timezone is unconfirmed")
    if ingestion_mode == "live" and ingested_at < observed_at:
        raise ValueError("live observation ingested before it was observed")


def above_danger_level(
    water_level_m: float | None,
    danger_level_m: float | None,
    datum: str,
    danger_level_datum: str | None,
) -> bool | None:
    """Exceedance only when level, danger level and datum all line up."""
    if datum not in DATUMS:
        raise ValueError(f"unknown datum: {datum!r}")
    if (water_level_m is None or danger_level_m is None
            or datum == "unknown" or danger_level_datum != datum):
        return None
    return water_level_m >= danger_level_m
