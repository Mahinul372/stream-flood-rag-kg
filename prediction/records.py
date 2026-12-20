"""Typed records for the River Severn next-water-day prediction task.

Timing convention (UK water day): water day ``D`` runs 09:00 GMT on
``D`` to 08:59 GMT on ``D+1``.  A prediction issued at 09:00 GMT on
``D+1`` may use complete water days up to and including ``D`` and
predicts exceedance during water day ``D+1``.  ``feature_day`` is
``D``; ``label_day`` is ``D+1``; ``issue_time`` is 09:00 UTC on
``label_day``.  Features therefore never use the label day.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Mapping


def issue_time_for(feature_day: date) -> datetime:
    """09:00 UTC at the start of the label water day (feature_day + 1)."""
    return datetime.combine(feature_day + timedelta(days=1),
                            time(9, 0), tzinfo=timezone.utc)


@dataclass(frozen=True)
class PredictionRow:
    station_key: str
    feature_day: date
    features: Mapping[str, float | None]
    # Label name -> 0/1, or None when the threshold is not published
    # for the station or the label-day value is missing.
    labels: Mapping[str, int | None]
    # Label name -> target value / threshold (derived, unitless).
    target_ratios: Mapping[str, float | None] = field(default_factory=dict)
    split: str = "unassigned"   # train | validation | test | embargo_excluded

    @property
    def label_day(self) -> date:
        return self.feature_day + timedelta(days=1)

    @property
    def issue_time(self) -> datetime:
        return issue_time_for(self.feature_day)
