"""24-hour danger-level labels.

Definition (DATA_AUDIT.md section 6): for station ``s`` and issue time
``t``, ``label = 1`` iff ``water_level(s, t+24h) >= danger_level(s, t+24h)``
using the danger level contemporaneous with the target observation.

Tolerance policy is explicit and exact by default: an observation must exist
at exactly ``t + horizon``.  A caller may opt into ``nearest_within`` with a
stated tolerance; the matched deviation is then recorded on the result so a
deviating label can never masquerade as an exact one.  Missing target
observations yield ``label=None`` with a reason -- never an imputed 0.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Iterable, Sequence

from .records import StationObservation, require_aware

DEFAULT_HORIZON = timedelta(hours=24)


class ToleranceMode(str, Enum):
    EXACT = "exact"
    NEAREST_WITHIN = "nearest_within"


@dataclass(frozen=True)
class LabelTolerancePolicy:
    mode: ToleranceMode = ToleranceMode.EXACT
    tolerance: timedelta = timedelta(0)

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ToleranceMode):
            object.__setattr__(self, "mode", ToleranceMode(self.mode))
        if self.tolerance < timedelta(0):
            raise ValueError("tolerance must be >= 0")
        if self.mode is ToleranceMode.EXACT and self.tolerance != timedelta(0):
            raise ValueError("exact policy requires zero tolerance")
        if self.mode is ToleranceMode.NEAREST_WITHIN and self.tolerance == timedelta(0):
            raise ValueError("nearest_within policy requires a positive tolerance")


EXACT_POLICY = LabelTolerancePolicy()


@dataclass(frozen=True)
class LabelResult:
    station_id: str
    issue_time: datetime
    target_time: datetime
    label: int | None  # 1, 0, or None when unlabelled
    reason: str
    matched_observation: StationObservation | None = None
    deviation_seconds: float | None = None

    @property
    def is_labelled(self) -> bool:
        return self.label is not None


def make_label(
    observations: Iterable[StationObservation],
    *,
    station_id: str,
    issue_time: datetime,
    horizon: timedelta = DEFAULT_HORIZON,
    policy: LabelTolerancePolicy = EXACT_POLICY,
    expected_datum: str | None = None,
) -> LabelResult:
    """Build one label, or an explicit unlabelled result when data are absent.

    Note: label construction legitimately looks at ``issue_time + horizon``;
    that future observation must never enter the feature row (see
    ``features.validate_no_leakage``).  ``available_at`` of the target is
    irrelevant to the label definition (it is ground truth, not a feature).
    """

    require_aware(issue_time, "issue_time")
    if horizon <= timedelta(0):
        raise ValueError("horizon must be positive")
    target_time = issue_time + horizon

    candidates = [o for o in observations if o.station_id == station_id]
    if expected_datum is not None:
        mismatched = [o for o in candidates if o.datum != expected_datum]
        candidates = [o for o in candidates if o.datum == expected_datum]
        if mismatched and not candidates:
            return LabelResult(
                station_id, issue_time, target_time, None,
                f"datum_mismatch: no observations in expected datum {expected_datum!r}",
            )

    if policy.mode is ToleranceMode.EXACT:
        matches = [o for o in candidates if o.observed_at == target_time]
        if not matches:
            return LabelResult(
                station_id, issue_time, target_time, None,
                "missing_target_observation: no observation at exactly issue+horizon",
            )
        if len(matches) > 1:
            raise ValueError(
                f"duplicate observations for {station_id!r} at {target_time.isoformat()}; "
                "resolve upstream rather than picking one silently"
            )
        matched = matches[0]
        deviation = 0.0
    else:
        within = [
            o for o in candidates
            if abs(o.observed_at - target_time) <= policy.tolerance
        ]
        if not within:
            return LabelResult(
                station_id, issue_time, target_time, None,
                "missing_target_observation: none within stated tolerance of issue+horizon",
            )
        # Nearest wins; ties break to the earlier observation, deterministically.
        matched = min(within, key=lambda o: (abs(o.observed_at - target_time), o.observed_at))
        deviation = (matched.observed_at - target_time).total_seconds()

    return LabelResult(
        station_id=station_id,
        issue_time=issue_time,
        target_time=target_time,
        label=1 if matched.at_or_above_danger else 0,
        reason="labelled" if deviation == 0 else "labelled_within_tolerance",
        matched_observation=matched,
        deviation_seconds=deviation,
    )


def make_labels(
    observations: Sequence[StationObservation],
    issues: Iterable[tuple[str, datetime]],
    *,
    horizon: timedelta = DEFAULT_HORIZON,
    policy: LabelTolerancePolicy = EXACT_POLICY,
    expected_datum: str | None = None,
) -> list[LabelResult]:
    """Labels for many ``(station_id, issue_time)`` pairs, order preserved."""

    return [
        make_label(
            observations,
            station_id=station_id,
            issue_time=issue_time,
            horizon=horizon,
            policy=policy,
            expected_datum=expected_datum,
        )
        for station_id, issue_time in issues
    ]
