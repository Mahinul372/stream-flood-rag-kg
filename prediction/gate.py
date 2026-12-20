"""Severn prediction feasibility / label gate.

Bankfull/QMED exceedance is rare, so before a task's metrics are
interpreted this gate checks the labelled positive counts by split.
It does not block training when train positives exist -- sparse
tasks are still evaluated -- but it forces explicit warnings.  It
blocks training only when the train split has no positives.  A
validation split with no positives (QMED, 2015-2019, in the real
data) cannot choose a decision threshold, so evaluation falls back
to the fixed 0.5 threshold and flags it; the threshold is never
chosen on test.  Q05, the secondary higher-prevalence task, passes
through the same gate for consistency.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from prediction.records import PredictionRow
from prediction.splits import SPLIT_NAMES, count_positive_events, split_rows

SPARSE_TEST_POSITIVES = 10
SPARSE_TRAIN_POSITIVES = 20


@dataclass(frozen=True)
class GateResult:
    label: str
    feasible: bool
    positives_by_split: Mapping[str, int]
    labelled_by_split: Mapping[str, int]
    positive_events_by_split: Mapping[str, int]
    warnings: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "feasible": self.feasible,
            "positives_by_split": dict(self.positives_by_split),
            "labelled_by_split": dict(self.labelled_by_split),
            "positive_events_by_split": dict(self.positive_events_by_split),
            "warnings": list(self.warnings),
        }


def evaluate_label_gate(rows: Sequence[PredictionRow], label: str) -> GateResult:
    grouped = split_rows(rows)
    positives = {
        split: sum(1 for row in grouped[split] if row.labels.get(label) == 1)
        for split in SPLIT_NAMES
    }
    labelled = {
        split: sum(1 for row in grouped[split]
                   if row.labels.get(label) is not None)
        for split in SPLIT_NAMES
    }
    events = {
        split: count_positive_events(grouped[split], label)
        for split in SPLIT_NAMES
    }
    warnings: list[str] = []
    feasible = True
    if positives["train"] == 0:
        feasible = False
        warnings.append("no train positives; model not trained")
    if positives["validation"] == 0:
        warnings.append(
            "no validation positives; ML decision threshold cannot be "
            "chosen on validation, fixed 0.5 fallback used")
    if 0 < positives["train"] < SPARSE_TRAIN_POSITIVES:
        warnings.append(
            f"only {positives['train']} train positives; model is "
            "fit on very few exceedance days")
    if positives["test"] < SPARSE_TEST_POSITIVES:
        warnings.append(
            f"only {positives['test']} test positives; test metrics "
            "are unstable and must not be over-interpreted")
    if labelled["test"] and positives["test"] == labelled["test"]:
        warnings.append("test split is all-positive; ranking metrics "
                        "that need negatives are undefined")
    return GateResult(
        label=label, feasible=feasible,
        positives_by_split=positives, labelled_by_split=labelled,
        positive_events_by_split=events, warnings=tuple(warnings),
    )
