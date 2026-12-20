"""Pure freshness/state classification for the dashboard.

No Streamlit, database, or network dependency lives here, so every rule is
unit-testable offline.

Honesty rules enforced by this module:

* Historical replay is *never* classified as live, however recent the
  replayed observation timestamp is.
* Synthetic/unit-test data is *never* classified as live.
* ``live`` requires an explicit live mode, a timezone-aware observation
  timestamp, a timezone-aware ingestion timestamp, and both ages within
  configurable thresholds. Anything unverifiable degrades to ``delayed``
  or ``no_data`` rather than being upgraded.
* Naive timestamps are rejected: Severn source timestamps must carry
  their timezone explicitly, so silently assuming one would fabricate
  alignment between EA observations, rainfall and warning records.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Union

__all__ = [
    "DataMode",
    "FreshnessAssessment",
    "FreshnessStatus",
    "FreshnessThresholds",
    "classify_freshness",
    "normalise_mode",
]


class FreshnessStatus(str, Enum):
    """What the dashboard is allowed to claim about a data feed."""

    LIVE = "live"
    DELAYED = "delayed"
    HISTORICAL_REPLAY = "historical_replay"
    SYNTHETIC_TEST = "synthetic_test"
    NO_DATA = "no_data"


class DataMode(str, Enum):
    """Declared provenance mode of a feed, as supplied by its producer."""

    LIVE = "live"
    DELAYED = "delayed"
    HISTORICAL_REPLAY = "historical_replay"
    SYNTHETIC_TEST = "synthetic_test"
    UNKNOWN = "unknown"


_MODE_ALIASES = {
    "live": DataMode.LIVE,
    "delayed": DataMode.DELAYED,
    "replay": DataMode.HISTORICAL_REPLAY,
    "historical_replay": DataMode.HISTORICAL_REPLAY,
    "historical-replay": DataMode.HISTORICAL_REPLAY,
    "synthetic": DataMode.SYNTHETIC_TEST,
    "synthetic_test": DataMode.SYNTHETIC_TEST,
    "synthetic-test": DataMode.SYNTHETIC_TEST,
    "unit_test": DataMode.SYNTHETIC_TEST,
    "unit-test": DataMode.SYNTHETIC_TEST,
}

_LABELS = {
    FreshnessStatus.LIVE: "Live",
    FreshnessStatus.DELAYED: "Delayed",
    FreshnessStatus.HISTORICAL_REPLAY: "Historical replay — not live",
    FreshnessStatus.SYNTHETIC_TEST: "Synthetic test data — not real observations",
    FreshnessStatus.NO_DATA: "No data",
}


def normalise_mode(mode: Union[str, DataMode, None]) -> DataMode:
    """Map a producer-supplied mode string to :class:`DataMode`.

    Unrecognised or missing modes become ``UNKNOWN``; they are never
    treated as live.
    """
    if isinstance(mode, DataMode):
        return mode
    if mode is None:
        return DataMode.UNKNOWN
    return _MODE_ALIASES.get(str(mode).strip().lower(), DataMode.UNKNOWN)


@dataclass(frozen=True)
class FreshnessThresholds:
    """Configurable freshness limits, in seconds.

    Defaults are placeholders for local configuration, not verified
    EA cadence facts. Operators must set them from the audited source
    cadence for the Severn feeds in use.
    """

    live_max_age_seconds: float = 3 * 3600.0
    live_max_ingestion_lag_seconds: float = 3600.0
    max_clock_skew_seconds: float = 300.0

    def __post_init__(self) -> None:
        for name in (
            "live_max_age_seconds",
            "live_max_ingestion_lag_seconds",
            "max_clock_skew_seconds",
        ):
            value = getattr(self, name)
            if value is None or value < 0:
                raise ValueError(f"{name} must be a non-negative number, got {value!r}")
        if self.live_max_age_seconds == 0:
            raise ValueError("live_max_age_seconds must be positive")


@dataclass(frozen=True)
class FreshnessAssessment:
    """Result of classifying one feed/observation."""

    status: FreshnessStatus
    reason: str
    age_seconds: Optional[float] = None
    ingestion_lag_seconds: Optional[float] = None

    @property
    def is_live(self) -> bool:
        """True only for a verified-live classification."""
        return self.status is FreshnessStatus.LIVE

    @property
    def label(self) -> str:
        """Human-facing label; replay/synthetic labels say 'not live'."""
        return _LABELS[self.status]


def _require_aware(name: str, value: Optional[datetime]) -> None:
    if value is not None and value.tzinfo is None:
        raise ValueError(
            f"{name} must be timezone-aware; naive Severn source "
            "timestamps must not be assumed to be in any timezone"
        )


def classify_freshness(
    mode: Union[str, DataMode, None],
    observed_at: Optional[datetime],
    ingested_at: Optional[datetime] = None,
    *,
    now: Optional[datetime] = None,
    thresholds: Optional[FreshnessThresholds] = None,
) -> FreshnessAssessment:
    """Classify a feed as live/delayed/replay/synthetic/no-data.

    Parameters
    ----------
    mode:
        Declared provenance (``live``, ``delayed``, ``historical_replay``,
        ``synthetic_test``; aliases accepted). Unknown modes can never
        be live.
    observed_at:
        When the source observed the value (timezone-aware).
    ingested_at:
        When this system ingested it (timezone-aware). Required for a
        live claim.
    now:
        Injectable clock for deterministic tests; defaults to UTC now.
    thresholds:
        Freshness limits; defaults to :class:`FreshnessThresholds`.
    """
    limits = thresholds or FreshnessThresholds()
    moment = now or datetime.now(timezone.utc)
    _require_aware("observed_at", observed_at)
    _require_aware("ingested_at", ingested_at)
    _require_aware("now", moment)

    declared = normalise_mode(mode)

    if observed_at is None:
        return FreshnessAssessment(
            FreshnessStatus.NO_DATA,
            "No observation timestamp is available; there is nothing to display.",
        )

    age = (moment - observed_at).total_seconds()
    lag = None
    if ingested_at is not None:
        lag = (ingested_at - observed_at).total_seconds()

    # Provenance wins over recency: replay/synthetic are never live.
    if declared is DataMode.HISTORICAL_REPLAY:
        return FreshnessAssessment(
            FreshnessStatus.HISTORICAL_REPLAY,
            "Declared historical replay; replayed observations are never live.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    if declared is DataMode.SYNTHETIC_TEST:
        return FreshnessAssessment(
            FreshnessStatus.SYNTHETIC_TEST,
            "Declared synthetic/unit-test data; not real observations.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    if declared is DataMode.DELAYED:
        return FreshnessAssessment(
            FreshnessStatus.DELAYED,
            "Declared delayed observations; not presented as live.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    if declared is DataMode.UNKNOWN:
        return FreshnessAssessment(
            FreshnessStatus.NO_DATA,
            "Provenance mode is missing or unrecognised, so no freshness "
            "claim can be made.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )

    # Declared live: verify, degrade to delayed on any doubt.
    if age < -limits.max_clock_skew_seconds:
        return FreshnessAssessment(
            FreshnessStatus.DELAYED,
            "Observation timestamp is in the future beyond the allowed "
            "clock skew; treating as delayed until clocks/timezone are verified.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    if ingested_at is None or lag is None:
        return FreshnessAssessment(
            FreshnessStatus.DELAYED,
            "No ingestion timestamp, so live delivery cannot be verified.",
            age_seconds=age,
            ingestion_lag_seconds=None,
        )
    if lag < -limits.max_clock_skew_seconds:
        return FreshnessAssessment(
            FreshnessStatus.DELAYED,
            "Ingestion timestamp precedes the observation beyond the "
            "allowed clock skew; timestamp semantics need verification.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    if age > limits.live_max_age_seconds:
        return FreshnessAssessment(
            FreshnessStatus.DELAYED,
            f"Observation age {age:.0f}s exceeds the live threshold "
            f"{limits.live_max_age_seconds:.0f}s.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    if lag > limits.live_max_ingestion_lag_seconds:
        return FreshnessAssessment(
            FreshnessStatus.DELAYED,
            f"Ingestion lag {lag:.0f}s exceeds the live threshold "
            f"{limits.live_max_ingestion_lag_seconds:.0f}s.",
            age_seconds=age,
            ingestion_lag_seconds=lag,
        )
    return FreshnessAssessment(
        FreshnessStatus.LIVE,
        "Declared live mode with observation age and ingestion lag "
        "within configured thresholds.",
        age_seconds=age,
        ingestion_lag_seconds=lag,
    )
