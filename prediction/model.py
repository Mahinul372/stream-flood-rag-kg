"""Two ML models: logistic regression and gradient-boosted trees.

Both are class-weighted (balanced) and use median imputation fit on
the training split only; logistic regression additionally standardises
with training-split means/scales.  Hyperparameters are fixed a priori
(not tuned on validation or test); validation is used only for
decision-threshold selection and Platt calibration, test for neither.

Logistic regression minimises mean class-weighted log loss plus
``(l2 / (2n)) * ||w||^2`` with an unpenalised intercept -- exactly
scikit-learn's ``LogisticRegression(C=1/l2, class_weight="balanced")``
objective.  It is solved with scikit-learn when installed (tight
tolerance), otherwise with a deterministic Newton/IRLS solver for the
same objective.  The previous numpy fallback used 600 steps of
full-batch gradient descent and did **not** converge on this
near-separable, collinear feature set: it understated primary-task
test AP as 0.868 where the converged objective gives ~0.96.  That was
a solver artefact, not model skill, so the fallback now solves the
stated objective to convergence and the backends agree.

Gradient boosting uses scikit-learn's ``HistGradientBoostingClassifier``
when installed (early stopping disabled: no random internal split of a
time series), otherwise a deterministic numpy implementation of
gradient-boosted decision stumps for log loss with Newton leaf values
and quantile-binned split candidates fit on the training split only.
The backend actually used is recorded in the metrics output, because
results differ slightly between backends.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

from prediction.features import FEATURE_NAMES
from prediction.records import PredictionRow

# Fixed a priori; not tuned on any split.
GRADIENT_BOOSTING_HYPERPARAMETERS = {
    "max_iter": 300,
    "learning_rate": 0.05,
    "max_leaf_nodes": 15,
    "min_samples_leaf": 40,
    "l2_regularization": 1.0,
    "early_stopping": False,
    "class_weight": "balanced (sample weights)",
    "random_state": 0,
}
# Numpy stump fallback: same iteration count/shrinkage spirit, depth 1.
_STUMP_ITERATIONS = 300
_STUMP_LEARNING_RATE = 0.1
_STUMP_BINS = 32


def _balanced_weights(labels: Sequence[int]) -> list[float]:
    positives = sum(labels)
    negatives = len(labels) - positives
    return [len(labels) / (2.0 * positives) if label == 1
            else len(labels) / (2.0 * negatives) for label in labels]


def _check_trainable(rows: Sequence[PredictionRow],
                     labels: Sequence[int]) -> None:
    if len(rows) != len(labels) or not rows:
        raise ValueError("rows/labels must be non-empty and equal length")
    positives = sum(labels)
    if positives == 0 or positives == len(labels):
        raise ValueError("cannot train a classifier on a single class")


def _raw_matrix(rows: Sequence[PredictionRow],
                feature_names: tuple[str, ...],
                medians: Sequence[float] | None = None,
                ) -> tuple[list[list[float]], list[float]]:
    """Feature matrix with median imputation.

    Medians are computed from ``rows`` when not supplied (training),
    and must be supplied for any other split so imputation never sees
    validation/test values.
    """
    columns: list[list[float | None]] = [
        [row.features.get(name) for row in rows] for name in feature_names]
    if medians is None:
        medians = []
        for column in columns:
            present = sorted(value for value in column if value is not None)
            medians.append(present[len(present) // 2] if present else 0.0)
    matrix = [[columns[j][i] if columns[j][i] is not None else medians[j]
               for j in range(len(feature_names))]
              for i in range(len(rows))]
    return matrix, list(medians)


def _train_matrix(rows: Sequence[PredictionRow],
                  feature_names: tuple[str, ...],
                  ) -> tuple[list[list[float]], list[float], list[float], list[float]]:
    """Median-imputed, standardised training matrix + fitted statistics."""
    raw, medians = _raw_matrix(rows, feature_names)
    means, scales = [], []
    for j in range(len(feature_names)):
        column = [row[j] for row in raw]
        mean = sum(column) / len(column)
        variance = sum((value - mean) ** 2 for value in column) / len(column)
        means.append(mean)
        scales.append(math.sqrt(variance) or 1.0)
    matrix = [[(row[j] - means[j]) / scales[j]
               for j in range(len(feature_names))] for row in raw]
    return matrix, medians, means, scales


@dataclass
class LogisticModel:
    backend: str
    feature_names: tuple[str, ...]
    medians: list[float]
    means: list[float]
    scales: list[float]
    weights: list[float]
    intercept: float

    def predict_proba(self, rows: Sequence[PredictionRow]) -> list[float]:
        raw, _ = _raw_matrix(rows, self.feature_names, self.medians)
        probabilities = []
        for values in raw:
            logit = self.intercept + sum(
                weight * (value - mean) / scale
                for weight, value, mean, scale in zip(
                    self.weights, values, self.means, self.scales))
            probabilities.append(
                1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, logit)))))
        return probabilities


def _newton_logistic(matrix: list[list[float]], labels: Sequence[int],
                     *, l2: float) -> tuple[list[float], float]:
    """Solve the stated logistic objective by Newton/IRLS with
    step-halving.  Deterministic; converges in ~15 iterations here."""
    import numpy as np

    x = np.asarray(matrix, dtype=float)
    y = np.asarray(labels, dtype=float)
    sample_weight = np.asarray(_balanced_weights(labels), dtype=float)
    n, d = x.shape
    lam = l2 / n
    weights = np.zeros(d)
    intercept = 0.0

    def objective(w, b) -> float:
        logits = np.clip(x @ w + b, -35, 35)
        losses = np.logaddexp(0.0, logits) - y * logits
        return float((sample_weight * losses).mean()
                     + 0.5 * lam * float(w @ w))

    current = objective(weights, intercept)
    for _ in range(100):
        logits = np.clip(x @ weights + intercept, -35, 35)
        probs = 1.0 / (1.0 + np.exp(-logits))
        residual = (probs - y) * sample_weight
        grad_w = x.T @ residual / n + lam * weights
        grad_b = float(residual.mean())
        curvature = sample_weight * probs * (1.0 - probs)
        hessian = (x.T * curvature) @ x / n + lam * np.eye(d)
        cross = x.T @ curvature / n
        system = np.block([[hessian, cross[:, None]],
                           [cross[None, :], np.array([[curvature.mean()]])]])
        gradient = np.concatenate([grad_w, [grad_b]])
        try:
            step = np.linalg.solve(system, gradient)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(system, gradient, rcond=None)[0]
        # Step-halving: never accept an objective increase.
        scale = 1.0
        for _halving in range(40):
            candidate_w = weights - scale * step[:-1]
            candidate_b = intercept - scale * float(step[-1])
            candidate = objective(candidate_w, candidate_b)
            if candidate <= current:
                break
            scale /= 2.0
        weights, intercept = candidate_w, candidate_b
        if abs(current - candidate) < 1e-12:
            current = candidate
            break
        current = candidate
    return [float(w) for w in weights], float(intercept)


def train_logistic(rows: Sequence[PredictionRow], labels: Sequence[int], *,
                   feature_names: tuple[str, ...] = FEATURE_NAMES,
                   l2: float = 1.0,
                   backend: str = "auto") -> LogisticModel:
    """Train on labelled training rows only.  Deterministic.

    ``backend`` is ``"auto"`` (scikit-learn if installed, else the
    Newton solver), ``"sklearn"`` or ``"numpy_newton"`` -- the latter
    two exist so tests can check the backends solve the same objective.
    """
    _check_trainable(rows, labels)
    if backend not in ("auto", "sklearn", "numpy_newton"):
        raise ValueError(f"unknown backend {backend!r}")
    matrix, medians, means, scales = _train_matrix(rows, feature_names)

    classifier_class = None
    if backend in ("auto", "sklearn"):
        try:
            from sklearn.linear_model import LogisticRegression
            classifier_class = LogisticRegression
        except ImportError:
            if backend == "sklearn":
                raise
    if classifier_class is not None:
        # tol tightened from the 1e-4 default: with near-separable
        # data the default stops visibly short of the optimum.
        try:
            classifier = classifier_class(
                alpha=l2, class_weight="balanced", max_iter=1000,
                solver="lbfgs", tol=1e-10)
        except TypeError:  # scikit-learn < 1.10 has no alpha parameter
            classifier = classifier_class(
                C=1.0 / l2, class_weight="balanced", max_iter=1000,
                solver="lbfgs", tol=1e-10)
        classifier.fit(matrix, list(labels))
        return LogisticModel(
            backend="sklearn_logistic_regression",
            feature_names=feature_names, medians=medians, means=means,
            scales=scales,
            weights=[float(w) for w in classifier.coef_[0]],
            intercept=float(classifier.intercept_[0]),
        )
    weights, intercept = _newton_logistic(matrix, labels, l2=l2)
    return LogisticModel(
        backend="numpy_newton_logistic_regression",
        feature_names=feature_names, medians=medians, means=means,
        scales=scales, weights=weights, intercept=intercept,
    )


@dataclass
class GradientBoostingModel:
    backend: str
    feature_names: tuple[str, ...]
    medians: list[float]
    hyperparameters: dict = field(
        default_factory=lambda: dict(GRADIENT_BOOSTING_HYPERPARAMETERS))
    _sklearn_classifier: object | None = None
    # Numpy fallback: (feature_index, threshold, left_value, right_value)
    _stumps: list[tuple[int, float, float, float]] = field(default_factory=list)
    _init_logit: float = 0.0
    _learning_rate: float = _STUMP_LEARNING_RATE

    def predict_proba(self, rows: Sequence[PredictionRow]) -> list[float]:
        raw, _ = _raw_matrix(rows, self.feature_names, self.medians)
        if self._sklearn_classifier is not None:
            probabilities = self._sklearn_classifier.predict_proba(raw)
            classes = list(self._sklearn_classifier.classes_)
            positive_column = classes.index(1)
            return [float(row[positive_column]) for row in probabilities]
        logits = [self._init_logit] * len(raw)
        for feature_index, threshold, left, right in self._stumps:
            for i, values in enumerate(raw):
                logits[i] += self._learning_rate * (
                    left if values[feature_index] <= threshold else right)
        return [1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, logit))))
                for logit in logits]


def _train_stump_boosting(matrix: list[list[float]],
                          labels: Sequence[int],
                          ) -> tuple[float, list[tuple[int, float, float, float]]]:
    """Gradient-boosted decision stumps for log loss (numpy fallback).

    Split candidates are training-split quantile bin boundaries;
    leaf values are Newton steps ``sum(w*r) / sum(w*p*(1-p))``.
    Deterministic: ties keep the earliest feature/threshold.
    """
    import numpy as np

    x = np.asarray(matrix, dtype=float)
    y = np.asarray(labels, dtype=float)
    sample_weight = np.asarray(_balanced_weights(labels), dtype=float)
    n, d = x.shape
    # Balanced weights make the weighted prevalence 0.5, so the
    # optimal constant logit is 0; compute it anyway for clarity.
    weighted_prevalence = float((sample_weight * y).sum()
                                / sample_weight.sum())
    init_logit = math.log(weighted_prevalence / (1.0 - weighted_prevalence))
    thresholds: list[np.ndarray] = []
    binned = np.zeros((n, d), dtype=int)
    for j in range(d):
        quantiles = np.unique(np.quantile(
            x[:, j], np.linspace(0, 1, _STUMP_BINS + 1)[1:-1]))
        thresholds.append(quantiles)
        binned[:, j] = np.searchsorted(quantiles, x[:, j], side="left")
    logits = np.full(n, init_logit)
    stumps: list[tuple[int, float, float, float]] = []
    for _iteration in range(_STUMP_ITERATIONS):
        probs = 1.0 / (1.0 + np.exp(-np.clip(logits, -35, 35)))
        residual = y - probs
        curvature = probs * (1.0 - probs)
        weighted_residual = sample_weight * residual
        weighted_curvature = sample_weight * curvature
        total_r = float(weighted_residual.sum())
        total_c = float(weighted_curvature.sum())
        best: tuple[float, int, float, float, float] | None = None
        for j in range(d):
            if len(thresholds[j]) == 0:
                continue
            bins = len(thresholds[j]) + 1
            bin_r = np.bincount(binned[:, j], weights=weighted_residual,
                                minlength=bins)
            bin_c = np.bincount(binned[:, j], weights=weighted_curvature,
                                minlength=bins)
            left_r = np.cumsum(bin_r)[:-1]
            left_c = np.cumsum(bin_c)[:-1]
            right_r, right_c = total_r - left_r, total_c - left_c
            # Newton gain of the split (up to a constant factor).
            gain = (left_r ** 2 / np.maximum(left_c, 1e-12)
                    + right_r ** 2 / np.maximum(right_c, 1e-12))
            split = int(np.argmax(gain))
            if best is None or float(gain[split]) > best[0]:
                best = (float(gain[split]), j, float(thresholds[j][split]),
                        float(left_r[split] / max(left_c[split], 1e-12)),
                        float(right_r[split] / max(right_c[split], 1e-12)))
        if best is None:
            break
        _gain, j, threshold, left_value, right_value = best
        stumps.append((j, threshold, left_value, right_value))
        logits += _STUMP_LEARNING_RATE * np.where(
            x[:, j] <= threshold, left_value, right_value)
    return init_logit, stumps


def train_gradient_boosting(rows: Sequence[PredictionRow],
                            labels: Sequence[int], *,
                            feature_names: tuple[str, ...] = FEATURE_NAMES,
                            backend: str = "auto") -> GradientBoostingModel:
    """Train on labelled training rows only.  Deterministic.

    ``backend`` is ``"auto"``, ``"sklearn"`` (HistGradientBoosting) or
    ``"numpy_stumps"`` (fallback; also used by tests).
    """
    _check_trainable(rows, labels)
    if backend not in ("auto", "sklearn", "numpy_stumps"):
        raise ValueError(f"unknown backend {backend!r}")
    matrix, medians = _raw_matrix(rows, feature_names)

    classifier_class = None
    if backend in ("auto", "sklearn"):
        try:
            from sklearn.ensemble import HistGradientBoostingClassifier
            classifier_class = HistGradientBoostingClassifier
        except ImportError:
            if backend == "sklearn":
                raise
    if classifier_class is not None:
        params = {key: value for key, value
                  in GRADIENT_BOOSTING_HYPERPARAMETERS.items()
                  if key not in ("class_weight",)}
        classifier = classifier_class(**params)
        classifier.fit(matrix, list(labels),
                       sample_weight=_balanced_weights(labels))
        return GradientBoostingModel(
            backend="sklearn_hist_gradient_boosting",
            feature_names=feature_names, medians=medians,
            _sklearn_classifier=classifier,
        )
    init_logit, stumps = _train_stump_boosting(matrix, labels)
    hyperparameters = dict(GRADIENT_BOOSTING_HYPERPARAMETERS)
    hyperparameters.update({
        "max_iter": _STUMP_ITERATIONS,
        "learning_rate": _STUMP_LEARNING_RATE,
        "max_leaf_nodes": 2,
        "note": "numpy decision-stump fallback (scikit-learn absent)",
    })
    return GradientBoostingModel(
        backend="numpy_gradient_boosted_stumps",
        feature_names=feature_names, medians=medians,
        hyperparameters=hyperparameters,
        _stumps=stumps, _init_logit=init_logit,
    )
