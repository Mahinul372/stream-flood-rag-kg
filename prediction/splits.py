"""Chronological and station-holdout splits.  There is no random split.

Adjacent river observations and stations are dependent, so random row
splitting would leak.  Splits also *purge* training/validation examples
whose 24-hour label window reaches into the next split period, so a label
never depends on observations from the evaluation period.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Iterable, Sequence

from .features import FeatureRow
from .records import require_aware


@dataclass(frozen=True)
class PredictionExample:
    station_id: str
    issue_time: datetime
    label: int | None
    feature_row: FeatureRow | None = None
    region: str | None = None  # caller-supplied grouping for geographic splits

    def __post_init__(self) -> None:
        require_aware(self.issue_time, "issue_time")
        if self.label not in (0, 1, None):
            raise ValueError(f"label must be 0, 1, or None, got {self.label!r}")
        if self.feature_row is not None:
            if self.feature_row.station_id != self.station_id:
                raise ValueError("feature_row station_id does not match example")
            if self.feature_row.issue_time != self.issue_time:
                raise ValueError("feature_row issue_time does not match example")


@dataclass(frozen=True)
class SplitResult:
    train: tuple[PredictionExample, ...]
    validation: tuple[PredictionExample, ...]
    test: tuple[PredictionExample, ...]
    excluded_unlabelled: int = 0
    excluded_purged: int = 0

    def sizes(self) -> dict[str, int]:
        return {
            "train": len(self.train),
            "validation": len(self.validation),
            "test": len(self.test),
            "excluded_unlabelled": self.excluded_unlabelled,
            "excluded_purged": self.excluded_purged,
        }


def _labelled(examples: Iterable[PredictionExample]) -> tuple[list[PredictionExample], int]:
    labelled, unlabelled = [], 0
    for example in examples:
        if example.label is None:
            unlabelled += 1
        else:
            labelled.append(example)
    labelled.sort(key=lambda e: (e.issue_time, e.station_id))
    return labelled, unlabelled


def chronological_split(
    examples: Iterable[PredictionExample],
    *,
    test_start: datetime,
    validation_start: datetime | None = None,
    purge_horizon: timedelta = timedelta(hours=24),
) -> SplitResult:
    """Split by issue time: train < validation < test, with label purging.

    An example joins train only if ``issue_time + purge_horizon`` is before
    the next split starts (likewise validation before test).  Unlabelled
    examples are excluded and counted, never assigned a class.
    """

    require_aware(test_start, "test_start")
    if validation_start is not None:
        require_aware(validation_start, "validation_start")
        if validation_start >= test_start:
            raise ValueError("validation_start must be before test_start")
    if purge_horizon < timedelta(0):
        raise ValueError("purge_horizon must be >= 0")

    labelled, unlabelled = _labelled(examples)
    train, validation, test = [], [], []
    purged = 0
    for example in labelled:
        if example.issue_time >= test_start:
            test.append(example)
        elif validation_start is not None and example.issue_time >= validation_start:
            if example.issue_time + purge_horizon < test_start:
                validation.append(example)
            else:
                purged += 1
        else:
            next_start = validation_start if validation_start is not None else test_start
            if example.issue_time + purge_horizon < next_start:
                train.append(example)
            else:
                purged += 1
    return SplitResult(tuple(train), tuple(validation), tuple(test), unlabelled, purged)


def station_holdout_split(
    examples: Iterable[PredictionExample],
    *,
    holdout_station_ids: Iterable[str],
    test_start: datetime | None = None,
    purge_horizon: timedelta = timedelta(hours=24),
) -> SplitResult:
    """Geographic-generalization split: whole stations held out as test.

    With ``test_start`` given, this is also chronological: training uses
    non-holdout stations before the cutoff (purged by the label horizon)
    and test uses holdout stations at/after it.  Without it, all periods of
    holdout stations are test and all periods of the rest are train -- a
    pure spatial-generalization check that must be reported as such.
    """

    holdout = frozenset(holdout_station_ids)
    if not holdout:
        raise ValueError("holdout_station_ids must be non-empty")
    if test_start is not None:
        require_aware(test_start, "test_start")
    if purge_horizon < timedelta(0):
        raise ValueError("purge_horizon must be >= 0")

    labelled, unlabelled = _labelled(examples)
    present = {e.station_id for e in labelled}
    missing = holdout - present
    if missing:
        raise ValueError(f"holdout stations absent from labelled examples: {sorted(missing)}")
    if holdout >= present:
        raise ValueError("holdout must leave at least one training station")

    train, test = [], []
    purged = 0
    for example in labelled:
        if example.station_id in holdout:
            if test_start is None or example.issue_time >= test_start:
                test.append(example)
            # Holdout examples before test_start are unused, not trained on.
        else:
            if test_start is None:
                train.append(example)
            elif example.issue_time + purge_horizon < test_start:
                train.append(example)
            else:
                purged += 1
    return SplitResult(tuple(train), (), tuple(test), unlabelled, purged)


def region_holdout_split(
    examples: Sequence[PredictionExample],
    *,
    holdout_regions: Iterable[str],
    test_start: datetime | None = None,
    purge_horizon: timedelta = timedelta(hours=24),
) -> SplitResult:
    """Hold out caller-defined regions (mapped to their stations)."""

    regions = frozenset(holdout_regions)
    if not regions:
        raise ValueError("holdout_regions must be non-empty")
    if any(e.region is None for e in examples):
        raise ValueError("region holdout requires region on every example")
    stations = {e.station_id for e in examples if e.region in regions}
    if not stations:
        raise ValueError(f"no examples in holdout regions {sorted(regions)}")
    return station_holdout_split(
        examples,
        holdout_station_ids=stations,
        test_start=test_start,
        purge_horizon=purge_horizon,
    )


SeasonKey = Callable[[PredictionExample], str]


def default_season_key(example: PredictionExample) -> str:
    """Calendar year of issue time.

    The caller may supply a monsoon-season key instead; the default exists
    so season counting is explicit and auditable, not because calendar year
    is claimed to be the hydrologically correct season definition.
    """

    return str(example.issue_time.year)
