"""Payload validation for the River Severn flood-intelligence system.

Stdlib only. The contracts encode the audited Severn concepts in
DATA_AUDIT.md: a river observation carries flow (m3/s) and/or water
level (m, with an explicit datum), station flow thresholds are the
bankfull / QMED / Q05 values in m3/s, rainfall needs an explicit
unit/product/run, missing values are explicit and must never become
zero, coordinates are optional but range-checked when present, and
flood reports/warnings need title / original source / original URL /
publication timestamp for citation-grade use.

Synthetic fixtures in tests are labelled synthetic; nothing here invents
stations, observations, or results.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urlparse


class ValidationError(ValueError):
    """Raised when an envelope or payload fails validation."""


# Strings sources use for "missing" (audit: '-' in bulletins, blank fields).
MISSING_SENTINELS = frozenset({"", "-", "--", "null", "none", "nan", "n/a", "na"})


def require_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValidationError(f"{field} must be a mapping, got {type(value).__name__}")
    for key in value:
        if not isinstance(key, str) or not key:
            raise ValidationError(f"{field} keys must be non-empty strings")
    return value


def require_nonempty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    if value.strip().lower() in MISSING_SENTINELS:
        raise ValidationError(f"{field} is a missing-value sentinel, not a value")
    return value.strip()


def require_number(value: Any, field: str) -> float:
    """Return a finite float. Missing/None/sentinels are rejected, never 0."""
    if value is None:
        raise ValidationError(f"{field} is missing (None); missing is never zero")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(
            f"{field} must be a number, got {type(value).__name__}: {value!r}"
        )
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(f"{field} must be finite, got {value!r}")
    return number


def optional_number(payload: Mapping[str, Any], field: str) -> float | None:
    if field not in payload or payload[field] is None:
        return None
    return require_number(payload[field], field)


def require_aware_datetime(value: Any, field: str) -> datetime:
    if isinstance(value, str):
        value = parse_timestamp(value, field)
    if not isinstance(value, datetime):
        raise ValidationError(f"{field} must be a datetime or ISO-8601 string")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError(f"{field} must be timezone-aware: {value!r}")
    return value


def parse_timestamp(value: str, field: str = "timestamp") -> datetime:
    """Parse ISO-8601; a trailing 'Z' means UTC. Naive values are rejected."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty ISO-8601 string")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{field} is not valid ISO-8601: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValidationError(f"{field} must carry a timezone offset: {value!r}")
    return parsed


def format_timestamp_utc(value: datetime) -> str:
    """Canonical UTC form, e.g. 2026-01-01T00:00:00+00:00."""
    return require_aware_datetime(value, "timestamp").astimezone(timezone.utc).isoformat()


def validate_coordinates(payload: Mapping[str, Any]) -> None:
    """Coordinates are optional (unverified in audit) but paired + ranged."""
    has_lat = payload.get("latitude") is not None
    has_lon = payload.get("longitude") is not None
    if has_lat != has_lon:
        raise ValidationError("latitude and longitude must be supplied together or not at all")
    if not has_lat:
        return
    lat = require_number(payload["latitude"], "latitude")
    lon = require_number(payload["longitude"], "longitude")
    if not -90.0 <= lat <= 90.0:
        raise ValidationError(f"latitude out of range [-90, 90]: {lat}")
    if not -180.0 <= lon <= 180.0:
        raise ValidationError(f"longitude out of range [-180, 180]: {lon}")


def require_url(value: Any, field: str) -> str:
    url = require_nonempty_str(value, field)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValidationError(f"{field} must be an absolute http(s) URL: {value!r}")
    return url


def _require_fields(payload: Mapping[str, Any], fields: tuple[str, ...], kind: str) -> None:
    missing = [f for f in fields if f not in payload or payload[f] is None]
    if missing:
        raise ValidationError(f"{kind} payload missing required field(s): {', '.join(missing)}")


#: Flow-threshold fields (m3/s) a river observation may carry alongside
#: the measured flow: bankfull, QMED (median annual maximum flow) and
#: Q05 (5% annual exceedance probability flow). Thresholds are station
#: reference values with their own provenance; see DATA_AUDIT.md.
THRESHOLD_FLOW_FIELDS = ("bankfull_flow_m3s", "qmed_flow_m3s", "q05_flow_m3s")


def validate_river_observation(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """River observation payload for a Severn gauging station.

    Required: ``station_id`` and at least one measurement --
    ``flow_m3s`` (discharge, m3/s) and/or ``water_level_m`` (stage, m).
    A water level must declare its ``datum`` so levels are never
    silently compared across datums. Optional threshold flows
    (``bankfull_flow_m3s`` / ``qmed_flow_m3s`` / ``q05_flow_m3s``) are
    in m3/s and must be positive when present. ``water_day`` is the
    source-defined day label (ISO date string) used by the
    next-water-day prediction task; it is carried verbatim, never
    derived here from a guessed timezone convention.
    """
    require_mapping(payload, "payload")
    _require_fields(payload, ("station_id",), "river_observation")
    require_nonempty_str(payload["station_id"], "station_id")
    flow = optional_number(payload, "flow_m3s")
    level = optional_number(payload, "water_level_m")
    if flow is None and level is None:
        raise ValidationError(
            "river_observation payload needs flow_m3s and/or water_level_m; "
            "a missing measurement is never zero"
        )
    if flow is not None and flow < 0:
        raise ValidationError(f"flow_m3s must be non-negative, got {flow}")
    if level is not None:
        _require_fields(payload, ("datum",), "river_observation")
        require_nonempty_str(payload["datum"], "datum")
    elif payload.get("datum") is not None:
        require_nonempty_str(payload["datum"], "datum")
    for field in THRESHOLD_FLOW_FIELDS:
        threshold = optional_number(payload, field)
        if threshold is not None and threshold <= 0:
            raise ValidationError(f"{field} must be positive, got {threshold}")
    optional_number(payload, "recorded_highest_water_level_m")
    for field in ("station_name", "river_name", "catchment", "flood_area_id",
                  "flood_area_name", "water_day", "quality_flag"):
        if payload.get(field) is not None:
            require_nonempty_str(payload[field], field)
    if payload.get("is_tidal") is not None and not isinstance(payload["is_tidal"], bool):
        raise ValidationError("is_tidal must be a boolean when present")
    validate_coordinates(payload)
    return payload


RAINFALL_UNITS = frozenset({"mm/hr", "mm/day", "mm"})


def validate_rainfall_observation(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Rainfall payload: nonnegative, explicit unit, product and run.

    Product/run must travel with every observation because runs differ in
    latency and can shift distribution (audit section 2)."""
    require_mapping(payload, "payload")
    _require_fields(payload, ("value", "unit", "product", "run"), "rainfall_observation")
    value = require_number(payload["value"], "value")
    if value < 0:
        raise ValidationError(f"rainfall value must be nonnegative, got {value}")
    unit = require_nonempty_str(payload["unit"], "unit")
    if unit not in RAINFALL_UNITS:
        raise ValidationError(f"rainfall unit must be one of {sorted(RAINFALL_UNITS)}, got {unit!r}")
    require_nonempty_str(payload["product"], "product")
    require_nonempty_str(payload["run"], "run")
    if unit == "mm":
        # An accumulation without its period is ambiguous.
        period = require_number(payload.get("accumulation_period_hours"),
                                 "accumulation_period_hours")
        if period <= 0:
            raise ValidationError("accumulation_period_hours must be positive")
    completeness = optional_number(payload, "completeness_fraction")
    if completeness is not None and not 0.0 <= completeness <= 1.0:
        raise ValidationError("completeness_fraction must be within [0, 1]")
    # Severn rainfall identity: EA rain gauge and/or NRFA catchment
    # series (IMERG satellite rainfall is an optional ablation input;
    # its product/run still travel with every value).
    for field in ("gauge_id", "catchment_id", "catchment_name", "station_id"):
        if payload.get(field) is not None:
            require_nonempty_str(payload[field], field)
    validate_coordinates(payload)
    return payload


def half_hourly_rate_to_accumulation_mm(rate_mm_per_hr: float,
                                        duration_hours: float = 0.5) -> float:
    """Convert a rate over an interval to accumulation in mm.

    Audit section 2: half-hourly IMERG `precipitation` is mm/hr, so
    accumulation = rate x 0.5 hr. Summing rates directly doubles rainfall.
    """
    rate = require_number(rate_mm_per_hr, "rate_mm_per_hr")
    duration = require_number(duration_hours, "duration_hours")
    if rate < 0:
        raise ValidationError("rainfall rate must be nonnegative")
    if duration <= 0:
        raise ValidationError("duration_hours must be positive")
    return rate * duration


def accumulate_half_hourly_rates_mm(rates_mm_per_hr) -> float:
    """Sum half-hourly mm/hr rates into total accumulation in mm."""
    total = 0.0
    for rate in rates_mm_per_hr:
        total += half_hourly_rate_to_accumulation_mm(rate)
    return total


def validate_flood_report(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Flood-report payload: title, original source organisation, original
    URL, and publication timestamp are all required for citation-grade use.
    The original organisation is credited, never the aggregator."""
    require_mapping(payload, "payload")
    _require_fields(
        payload,
        ("title", "source_organization", "original_url", "published_at"),
        "flood_report",
    )
    require_nonempty_str(payload["title"], "title")
    require_nonempty_str(payload["source_organization"], "source_organization")
    require_url(payload["original_url"], "original_url")
    require_aware_datetime(payload["published_at"], "published_at")
    if payload.get("canonical_url") is not None:
        require_url(payload["canonical_url"], "canonical_url")
    if payload.get("summary") is not None and not isinstance(payload["summary"], str):
        raise ValidationError("summary must be a string when present")
    # Severn warning/report identity: flood area and warning severity
    # are carried verbatim from the source record when present.
    for field in ("flood_area_id", "flood_area_name", "warning_severity",
                  "warning_type", "station_id", "river_name"):
        if payload.get(field) is not None:
            require_nonempty_str(payload[field], field)
    validate_coordinates(payload)
    return payload


PAYLOAD_VALIDATORS = {
    "river_observation": validate_river_observation,
    "rainfall_observation": validate_rainfall_observation,
    "flood_report": validate_flood_report,
}


def validate_payload(event_type: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
    validator = PAYLOAD_VALIDATORS.get(event_type)
    if validator is None:
        raise ValidationError(
            f"unknown event_type {event_type!r}; expected one of {sorted(PAYLOAD_VALIDATORS)}"
        )
    return validator(payload)
