"""Binary classification metrics, standard library only.

Definitions are stated precisely because names like "PR-AUC" are used for
two different quantities.  :func:`average_precision` is the step-wise
area under the precision-recall curve, ``sum (R_n - R_{n-1}) * P_n`` over
distinct score thresholds (ties grouped) -- the quantity scikit-learn
reports as ``average_precision_score``.  It is undefined with no positive
examples and raises rather than inventing a number.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class ConfusionMatrix:
    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int

    @property
    def total(self) -> int:
        return (
            self.true_positive + self.false_positive
            + self.true_negative + self.false_negative
        )


@dataclass(frozen=True)
class BinaryMetrics:
    threshold: float
    confusion: ConfusionMatrix
    precision: float
    recall: float
    f1: float
    average_precision: float | None  # None only when undefined (no positives)


def _validate_binary(values: Sequence[int], name: str) -> list[int]:
    result = []
    for value in values:
        if value not in (0, 1):
            raise ValueError(f"{name} must contain only 0/1, got {value!r}")
        result.append(int(value))
    return result


def _validate_scores(scores: Sequence[float]) -> list[float]:
    result = []
    for score in scores:
        score = float(score)
        if not math.isfinite(score):
            raise ValueError(f"scores must be finite, got {score!r}")
        result.append(score)
    return result


def confusion_matrix(y_true: Sequence[int], y_pred: Sequence[int]) -> ConfusionMatrix:
    truth = _validate_binary(y_true, "y_true")
    predicted = _validate_binary(y_pred, "y_pred")
    if len(truth) != len(predicted):
        raise ValueError("y_true and y_pred must have equal length")
    if not truth:
        raise ValueError("cannot score an empty label set")
    tp = sum(1 for t, p in zip(truth, predicted) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(truth, predicted) if t == 0 and p == 1)
    tn = sum(1 for t, p in zip(truth, predicted) if t == 0 and p == 0)
    fn = sum(1 for t, p in zip(truth, predicted) if t == 1 and p == 0)
    return ConfusionMatrix(tp, fp, tn, fn)


def precision_score(y_true: Sequence[int], y_pred: Sequence[int]) -> float:
    """TP/(TP+FP); 0.0 when nothing is predicted positive (documented)."""

    cm = confusion_matrix(y_true, y_pred)
    denominator = cm.true_positive + cm.false_positive
    return cm.true_positive / denominator if denominator else 0.0


def recall_score(y_true: Sequence[int], y_pred: Sequence[int]) -> float:
    """TP/(TP+FN); 0.0 when there are no actual positives (documented)."""

    cm = confusion_matrix(y_true, y_pred)
    denominator = cm.true_positive + cm.false_negative
    return cm.true_positive / denominator if denominator else 0.0


def f1_score(y_true: Sequence[int], y_pred: Sequence[int]) -> float:
    precision = precision_score(y_true, y_pred)
    recall = recall_score(y_true, y_pred)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def average_precision(y_true: Sequence[int], y_score: Sequence[float]) -> float:
    """Step-wise PR area (average precision); ties grouped by threshold."""

    truth = _validate_binary(y_true, "y_true")
    scores = _validate_scores(y_score)
    if len(truth) != len(scores):
        raise ValueError("y_true and y_score must have equal length")
    positives = sum(truth)
    if positives == 0:
        raise ValueError("average precision is undefined with no positive examples")
    pairs = sorted(zip(scores, truth), key=lambda pair: pair[0], reverse=True)
    tp = fp = 0
    previous_recall = 0.0
    area = 0.0
    index = 0
    while index < len(pairs):
        threshold = pairs[index][0]
        while index < len(pairs) and pairs[index][0] == threshold:
            if pairs[index][1] == 1:
                tp += 1
            else:
                fp += 1
            index += 1
        recall = tp / positives
        precision = tp / (tp + fp)
        area += (recall - previous_recall) * precision
        previous_recall = recall
    return area


# Explicit alias: this is the average-precision form of PR-AUC, not the
# trapezoidal interpolation of the precision-recall curve.
pr_auc_average_precision = average_precision


def evaluate_binary(
    y_true: Sequence[int],
    y_score: Sequence[float],
    *,
    threshold: float = 0.5,
) -> BinaryMetrics:
    """Threshold metrics plus average precision (None if no positives)."""

    truth = _validate_binary(y_true, "y_true")
    scores = _validate_scores(y_score)
    if len(truth) != len(scores):
        raise ValueError("y_true and y_score must have equal length")
    if not truth:
        raise ValueError("cannot score an empty label set")
    predicted = [1 if score >= threshold else 0 for score in scores]
    cm = confusion_matrix(truth, predicted)
    return BinaryMetrics(
        threshold=float(threshold),
        confusion=cm,
        precision=precision_score(truth, predicted),
        recall=recall_score(truth, predicted),
        f1=f1_score(truth, predicted),
        average_precision=average_precision(truth, scores) if sum(truth) else None,
    )
