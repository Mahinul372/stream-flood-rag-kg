"""Pure-Python mirrors of the silver-layer validity rules (Severn).

These helpers let producers and unit tests reject bad records before
they reach PostgreSQL. They encode only rules grounded in
DATA_AUDIT.md: missing stays missing (never zero), coordinates are a
provenanced pair, rainfall and flow are non-negative, thresholds are
positive m3/s values, datum/timezone are never assumed, and tidal
stations are out of prediction scope.
"""

from __future__ import annotations

from datetime import datetime

INGESTION_MODES = frozenset(
    {"live", "delayed", "historical_replay", "historical_backfill", "synthetic_test", "unknown"}
)
DATUMS = frozenset({"mAOD", "station_datum", "unknown"})
THRESHOLD_TYPES = frozenset({"bankfull", "qmed", "q05"})
MISSING_MARKERS = frozenset({"", "-", "—", "null", "none", "n/a"})


def parse_optional_level(raw: str | None) -> float | None:
    """Parse a source level/flow string; explicit missing markers become None."""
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
    """Half-hourly rate -> accumulation (rate x 0.5 hr). Applies to the
    optional IMERG ablation input; EA/NRFA accumulations are used as
    supplied with their stated period."""
    if rate_mm_per_hr < 0:
        raise ValueError("rate must be non-negative")
    return rate_mm_per_hr * 0.5


def validate_observation_times(
    observed_at: datetime, ingested_at: datetime, ingestion_mode: str
) -> None:
    if ingestion_mode not in INGESTION_MODES:
        raise ValueError(f"unknown ingestion_mode: {ingestion_mode!r}")
    if observed_at.tzinfo is None or ingested_at.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware; timezone is never assumed")
    if ingestion_mode == "live" and ingested_at < observed_at:
        raise ValueError("live observation ingested before it was observed")


def validate_threshold(threshold_type: str, threshold_flow_m3s: float | None) -> None:
    """Bankfull/QMED/Q05 thresholds are positive flows in m3/s."""
    if threshold_type not in THRESHOLD_TYPES:
        raise ValueError(f"unknown threshold_type: {threshold_type!r}")
    if threshold_flow_m3s is None or threshold_flow_m3s <= 0:
        raise ValueError(
            f"{threshold_type} threshold must be a positive flow in m3/s, "
            f"got {threshold_flow_m3s!r}"
        )


def above_threshold(
    flow_m3s: float | None,
    threshold_flow_m3s: float | None,
) -> bool | None:
    """Exceedance only when flow and threshold both exist (both m3/s).

    Returns None (unknown) rather than False when either side is
    missing, so a missing flow can never read as "below bankfull".
    """
    if flow_m3s is None or threshold_flow_m3s is None:
        return None
    if flow_m3s < 0:
        raise ValueError(f"flow_m3s must be non-negative: {flow_m3s}")
    if threshold_flow_m3s <= 0:
        raise ValueError(f"threshold must be positive: {threshold_flow_m3s}")
    return flow_m3s >= threshold_flow_m3s


def margin_to_threshold_m3s(
    flow_m3s: float | None,
    threshold_flow_m3s: float | None,
) -> float | None:
    """Threshold minus flow (m3/s); negative means above threshold."""
    if above_threshold(flow_m3s, threshold_flow_m3s) is None:
        return None
    assert flow_m3s is not None and threshold_flow_m3s is not None
    return threshold_flow_m3s - flow_m3s


def in_prediction_scope(is_tidal: bool | None) -> bool:
    """Prediction scope is the non-tidal Montford to Haw Bridge reach.

    Tidal stations (Gloucester-Sharpness) and stations whose tidal
    status is unclassified are out of scope.
    """
    return is_tidal is False
