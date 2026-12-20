"""Monitoring helpers: pure metrics and failure-recovery checks.

Nothing in this package probes a live service or claims a pipeline is
running; it computes over caller-supplied samples/records only.
"""

from .metrics import (
    consumer_lag,
    duplicate_rate,
    latency_summary,
    malformed_rate,
    message_quality_summary,
    percentile,
    throughput_from_timestamps,
    throughput_per_second,
)
from .reliability import (
    default_recovery_scenarios,
    evaluate_recovery,
    summarise_scenarios,
)

__all__ = [
    "consumer_lag",
    "default_recovery_scenarios",
    "duplicate_rate",
    "evaluate_recovery",
    "latency_summary",
    "malformed_rate",
    "message_quality_summary",
    "percentile",
    "summarise_scenarios",
    "throughput_from_timestamps",
    "throughput_per_second",
]
