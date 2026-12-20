"""Lazy scikit-learn logistic-regression adapter factory.

The factory (1) enforces the modelling gate on the intended training set,
then (2) lazily imports scikit-learn, raising a clear dependency error if
absent, and (3) returns an *unfitted* pipeline.  It never fits anything:
fitting is the caller's explicit step on real, gated data.  There is no
code path here that trains on synthetic fixtures.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from .features import rows_to_matrix
from .gate import ModellingGateConfig, assert_modelling_gate
from .splits import PredictionExample, SeasonKey, default_season_key


class MissingDependencyError(ImportError):
    """Raised when an optional modelling dependency is not installed."""


def create_logistic_regression_pipeline(
    *,
    training_examples: Iterable[PredictionExample],
    gate_config: ModellingGateConfig,
    season_key: SeasonKey = default_season_key,
    C: float = 1.0,
    max_iter: int = 1000,
    class_weight: str | dict[int, float] | None = "balanced",
) -> Any:
    """Return an unfitted impute -> scale -> logistic-regression pipeline.

    Median imputation and scaling live *inside* the pipeline so they are
    fitted on training data only when the caller calls ``fit``.
    ``class_weight="balanced"`` is a starting configuration for imbalanced
    labels, to be justified/compared on validation data -- not a result.
    """

    examples = list(training_examples)
    # Gate first: a data refusal must be reported as such even on a machine
    # without scikit-learn installed.
    assert_modelling_gate(
        examples, gate_config, season_key=season_key, dataset_name="training set"
    )
    if C <= 0:
        raise ValueError("C must be positive")
    if max_iter <= 0:
        raise ValueError("max_iter must be positive")
    try:
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise MissingDependencyError(
            "scikit-learn is required for the logistic-regression adapter but "
            "is not installed in this environment. Install it in the project "
            "virtual environment (e.g. `pip install scikit-learn`) after the "
            "data gate passes; the stdlib baseline/metrics need no dependency."
        ) from exc
    return Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "logistic_regression",
                LogisticRegression(C=C, max_iter=max_iter, class_weight=class_weight),
            ),
        ]
    )


def training_matrix_and_labels(
    examples: Sequence[PredictionExample], feature_names: Sequence[str]
) -> tuple[list[list[float | None]], list[int]]:
    """Assemble (X, y) from labelled examples with feature rows.

    Unlabelled examples and examples without feature rows raise instead of
    being silently dropped, so the fitted set always matches the gated set.
    """

    rows = []
    labels: list[int] = []
    for example in examples:
        if example.label is None:
            raise ValueError(
                f"unlabelled example {example.station_id!r} at "
                f"{example.issue_time.isoformat()} cannot enter training"
            )
        if example.feature_row is None:
            raise ValueError(
                f"example {example.station_id!r} at {example.issue_time.isoformat()} "
                "has no feature_row"
            )
        rows.append(example.feature_row)
        labels.append(example.label)
    return rows_to_matrix(rows, feature_names), labels
