"""One ML model: L2-regularised, class-weighted logistic regression.

Uses scikit-learn when it is installed; otherwise a numpy
implementation (standardisation and median imputation fit on the
training split only, full-batch gradient descent with a fixed seed
free deterministic initialisation).  The backend actually used is
recorded in the metrics output, because results differ slightly
between backends.  In the build environment for the committed
results scikit-learn was not installed, so the numpy backend ran.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from prediction.features import FEATURE_NAMES
from prediction.records import PredictionRow


@dataclass
class LogisticModel:
    backend: str
    feature_names: tuple[str, ...]
    medians: list[float]
    means: list[float]
    scales: list[float]
    weights: list[float]
    intercept: float

    def _matrix(self, rows: Sequence[PredictionRow]) -> list[list[float]]:
        matrix = []
        for row in rows:
            values = []
            for index, name in enumerate(self.feature_names):
                value = row.features.get(name)
                if value is None:
                    value = self.medians[index]
                values.append((value - self.means[index]) / self.scales[index])
            matrix.append(values)
        return matrix

    def predict_proba(self, rows: Sequence[PredictionRow]) -> list[float]:
        probabilities = []
        for values in self._matrix(rows):
            logit = self.intercept + sum(
                weight * value for weight, value in zip(self.weights, values))
            probabilities.append(1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, logit)))))
        return probabilities


def _train_matrix(rows: Sequence[PredictionRow],
                  feature_names: tuple[str, ...],
                  ) -> tuple[list[list[float]], list[float], list[float], list[float]]:
    columns: list[list[float]] = []
    medians, means, scales = [], [], []
    for name in feature_names:
        present = sorted(row.features[name] for row in rows
                         if row.features.get(name) is not None)
        median = present[len(present) // 2] if present else 0.0
        filled = [row.features[name] if row.features.get(name) is not None
                  else median for row in rows]
        mean = sum(filled) / len(filled)
        variance = sum((value - mean) ** 2 for value in filled) / len(filled)
        scale = math.sqrt(variance) or 1.0
        medians.append(median)
        means.append(mean)
        scales.append(scale)
        columns.append([(value - mean) / scale for value in filled])
    matrix = [[columns[j][i] for j in range(len(feature_names))]
              for i in range(len(rows))]
    return matrix, medians, means, scales


def train_logistic(rows: Sequence[PredictionRow], labels: Sequence[int], *,
                   feature_names: tuple[str, ...] = FEATURE_NAMES,
                   l2: float = 1.0, learning_rate: float = 0.5,
                   iterations: int = 600) -> LogisticModel:
    """Train on labelled training rows only.  Deterministic."""
    if len(rows) != len(labels) or not rows:
        raise ValueError("rows/labels must be non-empty and equal length")
    positives = sum(labels)
    if positives == 0 or positives == len(labels):
        raise ValueError("cannot train logistic regression on a single class")
    matrix, medians, means, scales = _train_matrix(rows, feature_names)

    try:
        from sklearn.linear_model import LogisticRegression
    except ImportError:
        LogisticRegression = None  # type: ignore[assignment]

    if LogisticRegression is not None:
        classifier = LogisticRegression(
            C=1.0 / l2, class_weight="balanced", max_iter=1000,
            solver="lbfgs")
        classifier.fit(matrix, list(labels))
        return LogisticModel(
            backend="sklearn_logistic_regression",
            feature_names=feature_names, medians=medians, means=means,
            scales=scales,
            weights=[float(w) for w in classifier.coef_[0]],
            intercept=float(classifier.intercept_[0]),
        )

    # Numpy backend: class-weighted logistic loss + L2, full-batch GD.
    import numpy as np

    x = np.asarray(matrix, dtype=float)
    y = np.asarray(labels, dtype=float)
    weights = np.zeros(x.shape[1], dtype=float)
    intercept = 0.0
    pos_weight = len(labels) / (2.0 * positives)
    neg_weight = len(labels) / (2.0 * (len(labels) - positives))
    sample_weight = np.where(y == 1, pos_weight, neg_weight)
    for _ in range(iterations):
        logits = x @ weights + intercept
        probs = 1.0 / (1.0 + np.exp(-np.clip(logits, -35, 35)))
        errors = (probs - y) * sample_weight
        grad_w = x.T @ errors / len(labels) + (l2 / len(labels)) * weights
        grad_b = float(errors.mean())
        weights -= learning_rate * grad_w
        intercept -= learning_rate * grad_b
    return LogisticModel(
        backend="numpy_logistic_regression",
        feature_names=feature_names, medians=medians, means=means,
        scales=scales, weights=[float(w) for w in weights],
        intercept=float(intercept),
    )
