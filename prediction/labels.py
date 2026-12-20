"""Next-water-day exceedance labels for the River Severn reach.

Thresholds are NRFA published station metadata (fetched, not
hard-coded): bankfull flow, QMED (median annual maximum peak flow)
and Q05 (gauged daily flow exceeded 5% of the time).

Bankfull and QMED are peak-flow quantities, so they are applied to
the label day's *daily maximum* flow.  Q05 is a daily-mean-flow
statistic, so it is applied to the label day's *daily mean* flow.
Mixing those up would misstate prevalence, so the pairing is fixed
here and stated in every output.

Tasks:
  primary   daily-max flow >= min(bankfull, QMED) where both are
            published, else the published one (Saxons Lode: bankfull)
  bankfull  daily-max flow >= bankfull
  qmed      daily-max flow >= QMED (unavailable at Saxons Lode)
  q05       daily-mean flow >= Q05 (secondary, higher prevalence)
"""

from __future__ import annotations

from typing import Mapping

from ingestion.nrfa import StationThresholds

LABEL_DEFINITIONS: dict[str, dict[str, str]] = {
    "primary": {
        "series": "flow_max_daily",
        "threshold": "primary_threshold",
        "description": (
            "next water day daily-max flow >= min(bankfull, QMED) "
            "where both published, else the published threshold"),
    },
    "bankfull": {
        "series": "flow_max_daily",
        "threshold": "bankfull_flow",
        "description": "next water day daily-max flow >= bankfull flow",
    },
    "qmed": {
        "series": "flow_max_daily",
        "threshold": "qmed_flow",
        "description": "next water day daily-max flow >= QMED",
    },
    "q05": {
        "series": "flow_mean_daily",
        "threshold": "q05_flow",
        "description": "next water day daily-mean flow >= Q05",
    },
}
LABEL_NAMES = tuple(LABEL_DEFINITIONS)


def threshold_for(label: str, thresholds: StationThresholds) -> float | None:
    if label == "primary":
        return thresholds.primary_threshold
    return getattr(thresholds, LABEL_DEFINITIONS[label]["threshold"])


def make_labels(
    label_day_values: Mapping[str, float | None],
    thresholds: StationThresholds,
) -> tuple[dict[str, int | None], dict[str, float | None]]:
    """Return (labels, target_ratios); missing stays missing, never 0."""
    labels: dict[str, int | None] = {}
    ratios: dict[str, float | None] = {}
    for label, definition in LABEL_DEFINITIONS.items():
        threshold = threshold_for(label, thresholds)
        value = label_day_values.get(definition["series"])
        if threshold is None or value is None:
            labels[label] = None
            ratios[label] = None
        else:
            labels[label] = 1 if value >= threshold else 0
            ratios[label] = value / threshold
    return labels, ratios
