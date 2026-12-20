"""Pure streaming-monitoring metric helpers.

Deterministic, dependency-free functions for throughput, latency
percentiles, consumer lag, and duplicate/malformed rates. They compute
over caller-supplied samples only — nothing here probes Kafka or claims
a pipeline is running. Synthetic numbers appear only in unit tests,
labelled as unit-test fixtures.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, Mapping, Optional, Sequence, Tuple

__all__ = [
    "ConsumerLagSummary",
    "LatencySummary",
    "MessageQualitySummary",
    "bucket_counts",
    "consumer_lag",
    "duplicate_rate",
    "latency_summary",
    "malformed_rate",
    "message_quality_summary",
    "percentile",
    "rate",
    "throughput_per_second",
    "throughput_from_timestamps",
]


def percentile(values: Sequence[float], p: float) -> Optional[float]:
    """Linear-interpolation percentile (``p`` in [0, 100]).

    Returns ``None`` for an empty sample instead of inventing a value.
    """
    if not 0.0 <= p <= 100.0:
        raise ValueError(f"percentile p must be within [0, 100], got {p!r}")
    sample = sorted(float(v) for v in values)
    if not sample:
        return None
    if len(sample) == 1:
        return sample[0]
    rank = (p / 100.0) * (len(sample) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sample[int(rank)]
    fraction = rank - low
    return sample[low] + fraction * (sample[high] - sample[low])


@dataclass(frozen=True)
class LatencySummary:
    count: int
    mean_ms: Optional[float]
    min_ms: Optional[float]
    max_ms: Optional[float]
    p50_ms: Optional[float]
    p95_ms: Optional[float]
    p99_ms: Optional[float]


def latency_summary(samples_ms: Iterable[float]) -> LatencySummary:
    """Summarise latency samples (milliseconds). Empty -> all ``None``."""
    sample = [float(v) for v in samples_ms]
    if any(v < 0 for v in sample):
        raise ValueError("latency samples must be non-negative")
    if not sample:
        return LatencySummary(0, None, None, None, None, None, None)
    return LatencySummary(
        count=len(sample),
        mean_ms=sum(sample) / len(sample),
        min_ms=min(sample),
        max_ms=max(sample),
        p50_ms=percentile(sample, 50),
        p95_ms=percentile(sample, 95),
        p99_ms=percentile(sample, 99),
    )


def throughput_per_second(event_count: int, window_seconds: float) -> float:
    """Events per second over a measured window."""
    if event_count < 0:
        raise ValueError("event_count must be non-negative")
    if window_seconds <= 0:
        raise ValueError("window_seconds must be positive")
    return event_count / window_seconds


def throughput_from_timestamps(timestamps: Sequence[datetime]) -> Optional[float]:
    """Events/sec between first and last timestamp.

    ``None`` when fewer than two timestamps or a zero-length span make
    the rate undefined (rather than reporting infinity or a guess).
    """
    if len(timestamps) < 2:
        return None
    ordered = sorted(timestamps)
    span = (ordered[-1] - ordered[0]).total_seconds()
    if span <= 0:
        return None
    # n events over the span between first and last arrival.
    return (len(ordered) - 1) / span


def bucket_counts(
    timestamps: Iterable[datetime],
    *,
    bucket_seconds: float,
    start: datetime,
) -> Tuple[int, ...]:
    """Deterministic fixed-width bucket counts starting at ``start``.

    Timestamps before ``start`` are rejected so a misaligned window is
    visible instead of silently dropped.
    """
    if bucket_seconds <= 0:
        raise ValueError("bucket_seconds must be positive")
    counts: Dict[int, int] = {}
    for ts in timestamps:
        offset = (ts - start).total_seconds()
        if offset < 0:
            raise ValueError("timestamp precedes bucket start")
        index = int(offset // bucket_seconds)
        counts[index] = counts.get(index, 0) + 1
    if not counts:
        return ()
    return tuple(counts.get(i, 0) for i in range(max(counts) + 1))


@dataclass(frozen=True)
class ConsumerLagSummary:
    per_partition: Dict[int, int]
    total_lag: int
    max_partition_lag: int
    partition_count: int


def consumer_lag(
    offsets: Mapping[int, Tuple[int, int]],
) -> ConsumerLagSummary:
    """Consumer lag from ``{partition: (log_end_offset, committed_offset)}``.

    Inconsistent offsets (negative, or committed beyond log end) raise
    ``ValueError`` — clamping them would hide exactly the failure this
    metric exists to surface.
    """
    per_partition: Dict[int, int] = {}
    for partition, (log_end, committed) in offsets.items():
        if log_end < 0 or committed < 0:
            raise ValueError(f"offsets must be non-negative (partition {partition})")
        if committed > log_end:
            raise ValueError(
                f"committed offset {committed} exceeds log end {log_end} "
                f"on partition {partition}"
            )
        per_partition[int(partition)] = int(log_end - committed)
    total = sum(per_partition.values())
    return ConsumerLagSummary(
        per_partition=per_partition,
        total_lag=total,
        max_partition_lag=max(per_partition.values(), default=0),
        partition_count=len(per_partition),
    )


def rate(numerator: int, denominator: int) -> Optional[float]:
    """``numerator / denominator``; ``None`` when denominator is zero."""
    if numerator < 0 or denominator < 0:
        raise ValueError("rate inputs must be non-negative")
    if numerator > denominator:
        raise ValueError("numerator cannot exceed denominator")
    if denominator == 0:
        return None
    return numerator / denominator


def duplicate_rate(duplicates: int, total_received: int) -> Optional[float]:
    return rate(duplicates, total_received)


def malformed_rate(malformed: int, total_received: int) -> Optional[float]:
    return rate(malformed, total_received)


@dataclass(frozen=True)
class MessageQualitySummary:
    total_received: int
    duplicates: int
    malformed: int
    failed: int
    accepted: int
    duplicate_rate: Optional[float]
    malformed_rate: Optional[float]
    failure_rate: Optional[float]
    acceptance_rate: Optional[float]


def message_quality_summary(
    *,
    total_received: int,
    duplicates: int = 0,
    malformed: int = 0,
    failed: int = 0,
) -> MessageQualitySummary:
    """Quality rates for one consumer window.

    ``accepted = total - duplicates - malformed - failed``; a negative
    result means the counters overlap or are wrong, so it raises.
    """
    for name, value in (
        ("total_received", total_received),
        ("duplicates", duplicates),
        ("malformed", malformed),
        ("failed", failed),
    ):
        if value < 0:
            raise ValueError(f"{name} must be non-negative")
    accepted = total_received - duplicates - malformed - failed
    if accepted < 0:
        raise ValueError(
            "duplicates + malformed + failed exceeds total_received; "
            "counters overlap or are inconsistent"
        )
    return MessageQualitySummary(
        total_received=total_received,
        duplicates=duplicates,
        malformed=malformed,
        failed=failed,
        accepted=accepted,
        duplicate_rate=rate(duplicates, total_received),
        malformed_rate=rate(malformed, total_received),
        failure_rate=rate(failed, total_received),
        acceptance_rate=rate(accepted, total_received),
    )
