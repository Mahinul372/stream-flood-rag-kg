"""River Severn next-water-day exceedance prediction.

Non-tidal reach Montford -> Buildwas -> Bewdley -> Saxons Lode ->
Haw Bridge.  Primary task: next water day daily-max flow at/above
the lower of NRFA published bankfull/QMED; Q05 daily-mean
exceedance is secondary.  See README.md.
"""

from prediction.analysis import (
    apply_platt,
    calibration_block,
    event_blocked_evaluation,
    fit_platt,
    operating_points,
    positive_events,
    station_held_out,
)
from prediction.baseline import persistence_score, upstream_score
from prediction.dataset import build_rows, index_series, summarise_rows
from prediction.evaluate import evaluate_all, evaluate_task
from prediction.features import FEATURE_NAMES, LeakageError, build_features
from prediction.gate import GateResult, evaluate_label_gate
from prediction.labels import LABEL_DEFINITIONS, LABEL_NAMES, make_labels
from prediction.metrics import (
    average_precision,
    best_f1_threshold,
    brier_score,
    calibration_summary,
    evaluate_scores,
    expected_calibration_error,
    log_loss,
    reliability_bins,
    roc_auc,
    threshold_sweep,
)
from prediction.model import (
    GRADIENT_BOOSTING_HYPERPARAMETERS,
    GradientBoostingModel,
    LogisticModel,
    train_gradient_boosting,
    train_logistic,
)
from prediction.records import PredictionRow, issue_time_for
from prediction.serving import (
    ServingArtifact,
    ServingResult,
    load_artifact,
    serve_from_daily_series,
)
from prediction.splits import assign_split, count_positive_events, split_rows

__all__ = [
    "FEATURE_NAMES",
    "GRADIENT_BOOSTING_HYPERPARAMETERS",
    "GateResult",
    "GradientBoostingModel",
    "LABEL_DEFINITIONS",
    "LABEL_NAMES",
    "LeakageError",
    "LogisticModel",
    "PredictionRow",
    "ServingArtifact",
    "ServingResult",
    "apply_platt",
    "assign_split",
    "average_precision",
    "best_f1_threshold",
    "brier_score",
    "build_features",
    "build_rows",
    "calibration_block",
    "calibration_summary",
    "count_positive_events",
    "evaluate_all",
    "evaluate_label_gate",
    "evaluate_scores",
    "evaluate_task",
    "load_artifact",
    "serve_from_daily_series",
    "event_blocked_evaluation",
    "expected_calibration_error",
    "fit_platt",
    "index_series",
    "issue_time_for",
    "log_loss",
    "make_labels",
    "operating_points",
    "persistence_score",
    "positive_events",
    "reliability_bins",
    "roc_auc",
    "split_rows",
    "station_held_out",
    "summarise_rows",
    "threshold_sweep",
    "train_gradient_boosting",
    "train_logistic",
    "upstream_score",
]
