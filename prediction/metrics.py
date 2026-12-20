"""Binary classification metrics, standard library only.

Definitions are stated precisely because names like "PR-AUC" are used
for two different quantities.  :func:`average_precision` is the
step-wise area under the precision-recall curve,
``sum (R_n - R_{n-1}) * P_n`` over distinct score thresholds (ties
grouped) -- the quantity scikit-learn reports as
``average_precision_score``.  It is undefined with no positives and
returns ``None`` in :func:`evaluate_scores` rather than inventing a
number.  The same applies to ROC-AUC with a single class.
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
        return (self.true_positive + self.false_positive
                + self.true_negative + self.false_negative)


def _validate(y_true: Sequence[int], y_score: Sequence[float]) -> tuple[list[int], list[float]]:
    truth = []
    for value in y_true:
        if value not in (0, 1):
            raise ValueError(f"y_true must contain only 0/1, got {value!r}")
        truth.append(int(value))
    scores = []
    for score in y_score:
        score = float(score)
        if not math.isfinite(score):
            raise ValueError(f"scores must be finite, got {score!r}")
        scores.append(score)
    if len(truth) != len(scores):
        raise ValueError("y_true and y_score must have equal length")
    if not truth:
        raise ValueError("cannot score an empty label set")
    return truth, scores


def confusion_matrix(y_true: Sequence[int], y_pred: Sequence[int]) -> ConfusionMatrix:
    truth, predicted = _validate(y_true, y_pred)
    return ConfusionMatrix(
        true_positive=sum(1 for t, p in zip(truth, predicted) if t == 1 and p == 1),
        false_positive=sum(1 for t, p in zip(truth, predicted) if t == 0 and p == 1),
        true_negative=sum(1 for t, p in zip(truth, predicted) if t == 0 and p == 0),
        false_negative=sum(1 for t, p in zip(truth, predicted) if t == 1 and p == 0),
    )


def average_precision(y_true: Sequence[int], y_score: Sequence[float]) -> float:
    truth, scores = _validate(y_true, y_score)
    positives = sum(truth)
    if positives == 0:
        raise ValueError("average precision is undefined with no positives")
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


pr_auc_average_precision = average_precision


def roc_auc(y_true: Sequence[int], y_score: Sequence[float]) -> float:
    """Rank-based ROC-AUC with tie correction (Mann-Whitney)."""
    truth, scores = _validate(y_true, y_score)
    positives = sum(truth)
    negatives = len(truth) - positives
    if positives == 0 or negatives == 0:
        raise ValueError("ROC-AUC is undefined with a single class")
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    index = 0
    while index < len(order):
        end = index
        while end + 1 < len(order) and scores[order[end + 1]] == scores[order[index]]:
            end += 1
        average_rank = (index + end) / 2.0 + 1.0
        for position in range(index, end + 1):
            ranks[order[position]] = average_rank
        index = end + 1
    rank_sum_pos = sum(rank for rank, t in zip(ranks, truth) if t == 1)
    return (rank_sum_pos - positives * (positives + 1) / 2.0) / (positives * negatives)


def brier_score(y_true: Sequence[int], y_prob: Sequence[float]) -> float:
    truth, probs = _validate(y_true, y_prob)
    return sum((p - t) ** 2 for t, p in zip(truth, probs)) / len(truth)


def evaluate_scores(y_true: Sequence[int], y_score: Sequence[float], *,
                    threshold: float,
                    scores_are_probabilities: bool = False) -> dict:
    """Threshold metrics + ranking metrics; undefined values are None."""
    truth, scores = _validate(y_true, y_score)
    predicted = [1 if score >= threshold else 0 for score in scores]
    cm = confusion_matrix(truth, predicted)
    precision = (cm.true_positive / (cm.true_positive + cm.false_positive)
                 if cm.true_positive + cm.false_positive else 0.0)
    recall = (cm.true_positive / (cm.true_positive + cm.false_negative)
              if cm.true_positive + cm.false_negative else 0.0)
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    positives = sum(truth)
    return {
        "n": len(truth),
        "positives": positives,
        "prevalence": positives / len(truth),
        "threshold": threshold,
        "tp": cm.true_positive, "fp": cm.false_positive,
        "tn": cm.true_negative, "fn": cm.false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "average_precision": (
            average_precision(truth, scores) if positives else None),
        "roc_auc": (
            roc_auc(truth, scores)
            if 0 < positives < len(truth) else None),
        "brier": brier_score(truth, scores) if scores_are_probabilities else None,
    }


def best_f1_threshold(y_true: Sequence[int], y_score: Sequence[float]) -> float:
    """Threshold maximising F1 -- select on validation, never on test."""
    truth, scores = _validate(y_true, y_score)
    if sum(truth) == 0:
        return 0.5
    candidates = sorted(set(scores), reverse=True)
    # Bound the search for very large score sets.
    if len(candidates) > 2000:
        step = len(candidates) / 2000
        candidates = [candidates[int(i * step)] for i in range(2000)]
    positives = sum(truth)
    best_threshold, best_f1 = candidates[0], -1.0
    for threshold in candidates:
        tp = fp = 0
        for truth_value, score in zip(truth, scores):
            if score >= threshold:
                if truth_value == 1:
                    tp += 1
                else:
                    fp += 1
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / positives if positives else 0.0
        f1 = (2 * precision * recall / (precision + recall)
              if precision + recall else 0.0)
        if f1 > best_f1:
            best_f1, best_threshold = f1, threshold
    return best_threshold
