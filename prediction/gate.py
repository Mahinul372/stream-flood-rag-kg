"""Class-imbalance summary and the modelling gate.

The audit imposes *no universal positive-count threshold*: how many
positives/seasons/coverage suffice depends on event clustering and the
intended claim.  Accordingly :class:`ModellingGateConfig` has no defaults
for its core thresholds -- the experimenter must state and justify them --
and the gate refuses (with reasons) when the supplied data do not meet the
stated thresholds.  Passing the gate is necessary, not sufficient, for a
publishable claim.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping

from .splits import PredictionExample, SeasonKey, default_season_key


class ModellingGateError(RuntimeError):
    """Raised when training is attempted on data that fail the gate."""


@dataclass(frozen=True)
class ClassImbalanceSummary:
    total: int
    labelled: int
    unlabelled: int
    positives: int
    negatives: int
    prevalence: float | None  # positives/labelled; None when unlabelled-only
    label_coverage: float  # labelled/total; 0.0 when total is 0
    stations: tuple[str, ...]
    seasons: tuple[str, ...]
    positive_seasons: tuple[str, ...]
    positives_by_station: Mapping[str, int]
    positives_by_season: Mapping[str, int]
    time_span_days: float | None


def summarize_class_imbalance(
    examples: Iterable[PredictionExample],
    *,
    season_key: SeasonKey = default_season_key,
) -> ClassImbalanceSummary:
    examples = list(examples)
    labelled = [e for e in examples if e.label is not None]
    positives = [e for e in labelled if e.label == 1]
    by_station: dict[str, int] = {}
    by_season: dict[str, int] = {}
    for example in positives:
        by_station[example.station_id] = by_station.get(example.station_id, 0) + 1
        season = season_key(example)
        by_season[season] = by_season.get(season, 0) + 1
    span = None
    if examples:
        times = [e.issue_time for e in examples]
        span = (max(times) - min(times)).total_seconds() / 86400.0
    return ClassImbalanceSummary(
        total=len(examples),
        labelled=len(labelled),
        unlabelled=len(examples) - len(labelled),
        positives=len(positives),
        negatives=len(labelled) - len(positives),
        prevalence=(len(positives) / len(labelled)) if labelled else None,
        label_coverage=(len(labelled) / len(examples)) if examples else 0.0,
        stations=tuple(sorted({e.station_id for e in examples})),
        seasons=tuple(sorted({season_key(e) for e in examples})),
        positive_seasons=tuple(sorted(by_season)),
        positives_by_station=dict(sorted(by_station.items())),
        positives_by_season=dict(sorted(by_season.items())),
        time_span_days=span,
    )


@dataclass(frozen=True)
class ModellingGateConfig:
    """Experimenter-stated minimums; core fields deliberately have no default."""

    min_positives: int
    min_negatives: int
    min_seasons: int
    min_positive_seasons: int | None = None
    min_stations: int | None = None
    min_label_coverage: float | None = None  # labelled/total in [0, 1]
    min_time_span_days: float | None = None

    def __post_init__(self) -> None:
        for name in ("min_positives", "min_negatives", "min_seasons",
                     "min_positive_seasons", "min_stations"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.min_label_coverage is not None and not 0.0 <= self.min_label_coverage <= 1.0:
            raise ValueError("min_label_coverage must be within [0, 1]")
        if self.min_time_span_days is not None and self.min_time_span_days < 0:
            raise ValueError("min_time_span_days must be >= 0")


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reasons: tuple[str, ...]  # empty iff passed
    summary: ClassImbalanceSummary
    config: ModellingGateConfig = field(repr=False)


def evaluate_modelling_gate(
    examples: Iterable[PredictionExample],
    config: ModellingGateConfig,
    *,
    season_key: SeasonKey = default_season_key,
) -> GateResult:
    """Check one dataset (train, validation, or test) against stated minimums.

    Evaluate each split separately: a training set passing says nothing
    about whether the chronological test period has enough positives to
    estimate recall/PR-AUC.
    """

    summary = summarize_class_imbalance(examples, season_key=season_key)
    reasons: list[str] = []
    if summary.positives < config.min_positives:
        reasons.append(
            f"positives {summary.positives} < required {config.min_positives}"
        )
    if summary.negatives < config.min_negatives:
        reasons.append(
            f"negatives {summary.negatives} < required {config.min_negatives}"
        )
    if len(summary.seasons) < config.min_seasons:
        reasons.append(
            f"distinct seasons {len(summary.seasons)} {list(summary.seasons)} "
            f"< required {config.min_seasons}"
        )
    if (
        config.min_positive_seasons is not None
        and len(summary.positive_seasons) < config.min_positive_seasons
    ):
        reasons.append(
            f"seasons containing positives {len(summary.positive_seasons)} "
            f"{list(summary.positive_seasons)} < required {config.min_positive_seasons} "
            "(positives concentrated in too few seasons/episodes)"
        )
    if config.min_stations is not None and len(summary.stations) < config.min_stations:
        reasons.append(
            f"distinct stations {len(summary.stations)} < required {config.min_stations}"
        )
    if (
        config.min_label_coverage is not None
        and summary.label_coverage < config.min_label_coverage
    ):
        reasons.append(
            f"label coverage {summary.label_coverage:.3f} "
            f"({summary.labelled}/{summary.total}) < required "
            f"{config.min_label_coverage:.3f}"
        )
    if config.min_time_span_days is not None:
        span = summary.time_span_days or 0.0
        if span < config.min_time_span_days:
            reasons.append(
                f"time span {span:.1f} days < required {config.min_time_span_days:.1f} days"
            )
    return GateResult(passed=not reasons, reasons=tuple(reasons),
                      summary=summary, config=config)


def assert_modelling_gate(
    examples: Iterable[PredictionExample],
    config: ModellingGateConfig,
    *,
    season_key: SeasonKey = default_season_key,
    dataset_name: str = "dataset",
) -> GateResult:
    """Return the passing result or raise :class:`ModellingGateError`."""

    result = evaluate_modelling_gate(examples, config, season_key=season_key)
    if not result.passed:
        raise ModellingGateError(
            f"modelling gate refused {dataset_name}: " + "; ".join(result.reasons)
            + ". Do not train or claim performance; obtain more real data or "
            "document a redesign (DATA_AUDIT.md section 6)."
        )
    return result
