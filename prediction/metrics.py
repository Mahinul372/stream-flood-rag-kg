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


def _validate_probabilities(y_true: Sequence[int],
                            y_prob: Sequence[float]) -> tuple[list[int], list[float]]:
    truth, probs = _validate(y_true, y_prob)
    for prob in probs:
        if not 0.0 <= prob <= 1.0:
            raise ValueError(f"probabilities must lie in [0, 1], got {prob!r}")
    return truth, probs


def brier_score(y_true: Sequence[int], y_prob: Sequence[float]) -> float:
    truth, probs = _validate_probabilities(y_true, y_prob)
    return sum((p - t) ** 2 for t, p in zip(truth, probs)) / len(truth)


def log_loss(y_true: Sequence[int], y_prob: Sequence[float], *,
             eps: float = 1e-15) -> float:
    """Mean binary log loss; probabilities clipped to [eps, 1-eps]."""
    truth, probs = _validate_probabilities(y_true, y_prob)
    total = 0.0
    for truth_value, prob in zip(truth, probs):
        clipped = min(max(prob, eps), 1.0 - eps)
        total += -(truth_value * math.log(clipped)
                   + (1 - truth_value) * math.log(1.0 - clipped))
    return total / len(truth)


def reliability_bins(y_true: Sequence[int], y_prob: Sequence[float], *,
                     n_bins: int = 10) -> list[dict]:
    """Equal-width reliability (calibration) bins over [0, 1].

    Bin ``i`` covers ``[i/n_bins, (i+1)/n_bins)`` except the last,
    which also includes 1.0.  Empty bins report ``n=0`` and ``None``
    for both means -- never an invented 0 frequency.
    """
    if n_bins < 1:
        raise ValueError("n_bins must be >= 1")
    truth, probs = _validate_probabilities(y_true, y_prob)
    bins = []
    for index in range(n_bins):
        lower, upper = index / n_bins, (index + 1) / n_bins
        members = [(t, p) for t, p in zip(truth, probs)
                   if lower <= p < upper or (index == n_bins - 1 and p == 1.0)]
        bins.append({
            "bin_lower": lower,
            "bin_upper": upper,
            "n": len(members),
            "positives": sum(t for t, _ in members),
            "mean_predicted": (
                sum(p for _, p in members) / len(members) if members else None),
            "observed_frequency": (
                sum(t for t, _ in members) / len(members) if members else None),
        })
    return bins


def expected_calibration_error(y_true: Sequence[int],
                               y_prob: Sequence[float], *,
                               n_bins: int = 10) -> float:
    """ECE: bin-size-weighted |mean predicted - observed frequency|."""
    truth, probs = _validate_probabilities(y_true, y_prob)
    return sum(
        (entry["n"] / len(truth))
        * abs(entry["mean_predicted"] - entry["observed_frequency"])
        for entry in reliability_bins(truth, probs, n_bins=n_bins)
        if entry["n"])


def calibration_summary(y_true: Sequence[int], y_prob: Sequence[float], *,
                        n_bins: int = 10,
                        reference_prevalence: float | None = None) -> dict:
    """Brier, log loss, ECE/MCE and reliability bins for probabilities.

    ``reference_prevalence`` (e.g. the *training* prevalence, never the
    evaluated split's) adds a climatology comparison: the Brier/log
    loss of constantly predicting that prevalence, and the Brier skill
    score ``1 - brier / brier_climatology`` (negative = worse than
    climatology).  The reference is supplied by the caller so this
    function cannot leak the evaluated split into the reference.
    """
    truth, probs = _validate_probabilities(y_true, y_prob)
    bins = reliability_bins(truth, probs, n_bins=n_bins)
    gaps = [abs(entry["mean_predicted"] - entry["observed_frequency"])
            for entry in bins if entry["n"]]
    summary = {
        "n": len(truth),
        "positives": sum(truth),
        "prevalence": sum(truth) / len(truth),
        "mean_predicted": sum(probs) / len(probs),
        "brier": brier_score(truth, probs),
        "log_loss": log_loss(truth, probs),
        "ece": sum((entry["n"] / len(truth)) * gap
                   for entry, gap in zip(
                       [e for e in bins if e["n"]], gaps)),
        "mce": max(gaps) if gaps else None,
        "n_bins": n_bins,
        "reliability_bins": bins,
    }
    if reference_prevalence is not None:
        if not 0.0 < reference_prevalence < 1.0:
            raise ValueError("reference_prevalence must lie in (0, 1)")
        climatology = [reference_prevalence] * len(truth)
        brier_climatology = brier_score(truth, climatology)
        summary["climatology_reference_prevalence"] = reference_prevalence
        summary["brier_climatology"] = brier_climatology
        summary["log_loss_climatology"] = log_loss(truth, climatology)
        # Skill is meaningless on a single-class split (climatology
        # Brier ~ 0 when there are no positives): report None there.
        summary["brier_skill_vs_climatology"] = (
            1.0 - summary["brier"] / brier_climatology
            if 0 < sum(truth) < len(truth) else None)
    return summary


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
        "log_loss": log_loss(truth, scores) if scores_are_probabilities else None,
        "ece": (expected_calibration_error(truth, scores)
                if scores_are_probabilities else None),
    }


def threshold_sweep(y_true: Sequence[int],
                    y_score: Sequence[float]) -> list[dict]:
    """Confusion/precision/recall/F-beta at every distinct threshold.

    One entry per distinct score, descending, predicting positive for
    ``score >= threshold`` (ties grouped, so an entry is exactly the
    operating point that threshold produces).  Computed in one sorted
    pass -- no candidate subsampling, so maxima taken over this sweep
    are exact.  Select operating points from a *validation* sweep;
    applying a frozen threshold to test is evaluation, not selection.
    """
    truth, scores = _validate(y_true, y_score)
    positives = sum(truth)
    negatives = len(truth) - positives
    pairs = sorted(zip(scores, truth), key=lambda pair: pair[0], reverse=True)
    sweep = []
    tp = fp = 0
    index = 0
    while index < len(pairs):
        threshold = pairs[index][0]
        while index < len(pairs) and pairs[index][0] == threshold:
            if pairs[index][1] == 1:
                tp += 1
            else:
                fp += 1
            index += 1
        fn, tn = positives - tp, negatives - fp
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / positives if positives else 0.0
        specificity = tn / negatives if negatives else 0.0

        def f_beta(beta: float) -> float:
            denominator = beta * beta * precision + recall
            return ((1 + beta * beta) * precision * recall / denominator
                    if denominator else 0.0)

        sweep.append({
            "threshold": threshold,
            "tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "precision": precision,
            "recall": recall,
            "specificity": specificity,
            "f1": f_beta(1.0),
            "f0_5": f_beta(0.5),
            "f2": f_beta(2.0),
            "youden_j": recall + specificity - 1.0,
            "alert_rate": (tp + fp) / len(truth),
        })
    return sweep


def best_f1_threshold(y_true: Sequence[int], y_score: Sequence[float]) -> float:
    """Threshold maximising F1 -- select on validation, never on test.

    Exact over all distinct scores; ties keep the highest threshold
    (fewest alerts for the same F1).
    """
    truth, scores = _validate(y_true, y_score)
    if sum(truth) == 0:
        return 0.5
    best = max(threshold_sweep(truth, scores), key=lambda e: e["f1"])
    # max() keeps the first maximum; the sweep is descending, so that
    # is the highest threshold attaining the best F1.
    return best["threshold"]
