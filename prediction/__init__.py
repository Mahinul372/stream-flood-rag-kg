"""River Severn next-water-day exceedance prediction.

Non-tidal reach Montford -> Buildwas -> Bewdley -> Saxons Lode ->
Haw Bridge.  Primary task: next water day daily-max flow at/above
the lower of NRFA published bankfull/QMED; Q05 daily-mean
exceedance is secondary.  See README.md.
"""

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
    evaluate_scores,
    roc_auc,
)
from prediction.model import LogisticModel, train_logistic
from prediction.records import PredictionRow, issue_time_for
from prediction.splits import assign_split, count_positive_events, split_rows

__all__ = [
    "FEATURE_NAMES",
    "GateResult",
    "LABEL_DEFINITIONS",
    "LABEL_NAMES",
    "LeakageError",
    "LogisticModel",
    "PredictionRow",
    "assign_split",
    "average_precision",
    "best_f1_threshold",
    "brier_score",
    "build_features",
    "build_rows",
    "count_positive_events",
    "evaluate_all",
    "evaluate_label_gate",
    "evaluate_scores",
    "evaluate_task",
    "index_series",
    "issue_time_for",
    "make_labels",
    "persistence_score",
    "roc_auc",
    "split_rows",
    "summarise_rows",
    "train_logistic",
    "upstream_score",
]
