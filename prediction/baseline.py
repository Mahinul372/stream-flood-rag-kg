"""Persistence and upstream baselines -- the references to beat.

Scores are unitless ratios to the relevant published threshold, so a
score of 1.0 is the natural decision threshold: "already at/above
threshold today (or upstream today), so predict exceedance tomorrow".
For the Q05 task the persistence ratio uses daily-mean flow over Q05;
for the peak tasks it uses daily-max flow over the primary threshold.
The upstream baseline falls back to persistence at Montford (no
upstream station in the reach) and when upstream data are missing;
the fallback is counted in evaluation output.
"""

from __future__ import annotations

import math

from prediction.records import PredictionRow


def persistence_score(row: PredictionRow, label: str) -> float:
    if label == "q05":
        log_ratio = row.features["log_flow_mean_over_q05"]
    else:
        log_ratio = row.features["log_flow_max_over_primary"]
    assert log_ratio is not None  # core feature, enforced at build time
    return math.exp(log_ratio)


def upstream_score(row: PredictionRow, label: str) -> tuple[float, bool]:
    """Return (score, used_persistence_fallback)."""
    if label == "q05":
        log_ratio = row.features.get("log_upstream_flow_mean_over_q05")
    else:
        log_ratio = row.features.get("log_upstream_flow_max_over_primary")
    if log_ratio is None:
        return persistence_score(row, label), True
    return math.exp(log_ratio), False
