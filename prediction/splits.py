"""Chronological, event-embargoed splits.  There is no random split.

Adjacent water days and stations in one flood event are dependent,
so rows are split by label day and an embargo window before each
boundary is excluded: a flood event straddling a boundary cannot put
near-duplicate rows on both sides.  Boundaries are water-year starts
(1 October).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable, Sequence

from prediction.records import PredictionRow

VALIDATION_START = date(2015, 10, 1)
TEST_START = date(2019, 10, 1)
EMBARGO_DAYS = 14
SPLIT_NAMES = ("train", "validation", "test")


def assign_split(label_day: date, *, validation_start: date = VALIDATION_START,
                 test_start: date = TEST_START,
                 embargo_days: int = EMBARGO_DAYS) -> str:
    embargo = timedelta(days=embargo_days)
    if label_day >= test_start:
        return "test"
    if label_day >= test_start - embargo:
        return "embargo_excluded"
    if label_day >= validation_start:
        return "validation"
    if label_day >= validation_start - embargo:
        return "embargo_excluded"
    return "train"


def split_rows(rows: Iterable[PredictionRow]) -> dict[str, list[PredictionRow]]:
    grouped: dict[str, list[PredictionRow]] = {
        name: [] for name in (*SPLIT_NAMES, "embargo_excluded")}
    for row in rows:
        grouped[row.split].append(row)
    return grouped


def count_positive_events(rows: Sequence[PredictionRow], label: str, *,
                          gap_days: int = 14) -> int:
    """Distinct exceedance events: positive label days (any station)
    separated by more than ``gap_days`` count as separate events."""
    positive_days = sorted({row.label_day for row in rows
                            if row.labels.get(label) == 1})
    if not positive_days:
        return 0
    events = 1
    for previous, current in zip(positive_days, positive_days[1:]):
        if (current - previous).days > gap_days:
            events += 1
    return events
