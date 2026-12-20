"""Persistence / distance-to-danger baseline.

The honest reference any learned model must beat: predict danger in 24h if
the station is already at/above danger (persistence), optionally widened by
a stated ``margin_m`` ("approaching danger").  The margin is configuration
to justify on validation data, not a tuned result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .features import FeatureRow, validate_no_leakage
from .records import StationObservation


@dataclass(frozen=True)
class DistanceToDangerBaseline:
    margin_m: float = 0.0

    def __post_init__(self) -> None:
        if self.margin_m < 0:
            raise ValueError("margin_m must be >= 0")

    def score_observation(self, observation: StationObservation) -> float:
        """Monotone risk score: level minus danger level (metres)."""

        return observation.water_level_m - observation.danger_level_m

    def predict_observation(self, observation: StationObservation) -> int:
        return 1 if observation.distance_to_danger_m <= self.margin_m else 0

    def score_row(self, row: FeatureRow) -> float:
        validate_no_leakage(row)
        distance = row.features.get("distance_to_danger_m")
        if distance is None:
            raise ValueError("feature row lacks distance_to_danger_m")
        return -distance

    def predict_row(self, row: FeatureRow) -> int:
        validate_no_leakage(row)
        distance = row.features.get("distance_to_danger_m")
        if distance is None:
            raise ValueError("feature row lacks distance_to_danger_m")
        return 1 if distance <= self.margin_m else 0

    def predict(self, rows: Sequence[FeatureRow]) -> list[int]:
        return [self.predict_row(row) for row in rows]

    def scores(self, rows: Sequence[FeatureRow]) -> list[float]:
        return [self.score_row(row) for row in rows]


# Persistence is the zero-margin special case, named for readability.
PersistenceBaseline = DistanceToDangerBaseline
