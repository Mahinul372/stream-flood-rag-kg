"""Unit tests for the prediction slice.

ALL records below are SYNTHETIC UNIT-TEST FIXTURES ONLY.  They verify
software behaviour (leakage rules, label definition, split/gate/metric
arithmetic) and must never be used for research claims or performance
reporting.  Real FFWC/NASA data remain gated (see DATA_AUDIT.md).
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from prediction import (
    DistanceToDangerBaseline,
    FeatureRow,
    LabelTolerancePolicy,
    LeakageError,
    MissingDependencyError,
    ModellingGateConfig,
    ModellingGateError,
    NoAvailableObservationError,
    PredictionExample,
    ProvenanceEntry,
    RainfallObservation,
    StationObservation,
    ToleranceMode,
    average_precision,
    build_features,
    chronological_split,
    confusion_matrix,
    create_logistic_regression_pipeline,
    evaluate_binary,
    evaluate_modelling_gate,
    f1_score,
    make_label,
    precision_score,
    recall_score,
    rows_to_matrix,
    station_holdout_split,
    summarize_class_imbalance,
    training_matrix_and_labels,
    validate_no_leakage,
)

UTC = timezone.utc
T0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)  # synthetic fixture time


def obs(station, when, level, danger=10.0, available=None, datum="mMSL"):
    """Synthetic fixture observation (unit-test only)."""
    return StationObservation(
        station_id=station,
        observed_at=when,
        available_at=available or when,
        water_level_m=level,
        danger_level_m=danger,
        datum=datum,
        source="synthetic-fixture",
    )


def rain(station, start, end, mm, available=None):
    """Synthetic fixture rainfall (unit-test only)."""
    return RainfallObservation(
        station_id=station,
        period_start=start,
        period_end=end,
        available_at=available or end,
        accumulation_mm=mm,
        source="synthetic-fixture",
    )


class RecordTests(unittest.TestCase):
    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            obs("SYN-A", datetime(2026, 7, 1, 9, 0), 9.0)

    def test_available_before_observed_rejected(self):
        with self.assertRaises(ValueError):
            obs("SYN-A", T0, 9.0, available=T0 - timedelta(hours=1))

    def test_distance_and_danger_flag(self):
        self.assertEqual(1.5, obs("SYN-A", T0, 8.5).distance_to_danger_m)
        self.assertTrue(obs("SYN-A", T0, 10.0).at_or_above_danger)
        self.assertFalse(obs("SYN-A", T0, 9.99).at_or_above_danger)

    def test_rainfall_validation(self):
        with self.assertRaises(ValueError):
            rain("SYN-A", T0, T0, 1.0)
        with self.assertRaises(ValueError):
            rain("SYN-A", T0 - timedelta(days=1), T0, -1.0)
        record = rain("SYN-A", T0 - timedelta(days=1), T0, 12.0)
        self.assertEqual(T0, record.observed_at)
        self.assertEqual(24.0, record.period_hours)


class LabelTests(unittest.TestCase):
    def test_exact_24h_label_uses_contemporaneous_danger(self):
        observations = [
            obs("SYN-A", T0, 9.0, danger=10.0),
            # Danger level changed by target time; contemporaneous value wins.
            obs("SYN-A", T0 + timedelta(hours=24), 10.2, danger=10.5),
        ]
        result = make_label(observations, station_id="SYN-A", issue_time=T0)
        self.assertEqual(0, result.label)
        self.assertEqual(0.0, result.deviation_seconds)

    def test_positive_label_at_exactly_danger(self):
        observations = [obs("SYN-A", T0 + timedelta(hours=24), 10.0, danger=10.0)]
        self.assertEqual(
            1, make_label(observations, station_id="SYN-A", issue_time=T0).label
        )

    def test_missing_target_is_unlabelled_not_zero(self):
        observations = [obs("SYN-A", T0 + timedelta(hours=23), 12.0)]
        result = make_label(observations, station_id="SYN-A", issue_time=T0)
        self.assertIsNone(result.label)
        self.assertIn("missing_target_observation", result.reason)

    def test_nearest_within_tolerance_records_deviation(self):
        observations = [obs("SYN-A", T0 + timedelta(hours=25), 11.0)]
        policy = LabelTolerancePolicy(
            mode=ToleranceMode.NEAREST_WITHIN, tolerance=timedelta(hours=2)
        )
        result = make_label(
            observations, station_id="SYN-A", issue_time=T0, policy=policy
        )
        self.assertEqual(1, result.label)
        self.assertEqual(3600.0, result.deviation_seconds)
        # Same data under the default exact policy stays unlabelled.
        self.assertIsNone(
            make_label(observations, station_id="SYN-A", issue_time=T0).label
        )

    def test_tolerance_policy_validation(self):
        with self.assertRaises(ValueError):
            LabelTolerancePolicy(mode=ToleranceMode.EXACT, tolerance=timedelta(hours=1))
        with self.assertRaises(ValueError):
            LabelTolerancePolicy(mode=ToleranceMode.NEAREST_WITHIN)

    def test_duplicate_target_raises(self):
        observations = [
            obs("SYN-A", T0 + timedelta(hours=24), 9.0),
            obs("SYN-A", T0 + timedelta(hours=24), 11.0),
        ]
        with self.assertRaises(ValueError):
            make_label(observations, station_id="SYN-A", issue_time=T0)


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.observations = [
            obs("SYN-A", T0 - timedelta(hours=24), 8.0),
            obs("SYN-A", T0 - timedelta(hours=3), 8.6),
            obs("SYN-A", T0, 9.0),
            # Future / not-yet-available records must never be used.
            obs("SYN-A", T0 + timedelta(hours=24), 12.0),
            obs("SYN-A", T0 - timedelta(hours=1), 99.0,
                available=T0 + timedelta(hours=2)),
        ]
        self.rainfall = [
            rain("SYN-A", T0 - timedelta(days=1), T0, 20.0),
            rain("SYN-A", T0 - timedelta(days=3), T0 - timedelta(days=1), 30.0),
            # Late-arriving rainfall: excluded by availability.
            rain("SYN-A", T0 - timedelta(days=7), T0 - timedelta(days=3), 100.0,
                 available=T0 + timedelta(hours=1)),
        ]

    def test_features_use_only_available_data(self):
        row = build_features(
            station_id="SYN-A", issue_time=T0,
            observations=self.observations, rainfall=self.rainfall,
        )
        self.assertEqual(9.0, row.features["water_level_m"])
        self.assertEqual(1.0, row.features["distance_to_danger_m"])
        self.assertAlmostEqual(0.4, row.features["level_change_3h_m"])
        self.assertAlmostEqual(1.0, row.features["level_change_24h_m"])
        self.assertEqual(20.0, row.features["rainfall_1d_mm"])
        self.assertEqual(50.0, row.features["rainfall_3d_mm"])
        self.assertEqual(50.0, row.features["rainfall_7d_mm"])  # late rain excluded
        self.assertAlmostEqual(3 / 7, row.features["rainfall_7d_coverage"])
        self.assertEqual(7.0, row.features["calendar_month"])
        validate_no_leakage(row)  # must not raise

    def test_missing_rainfall_is_none_not_zero(self):
        row = build_features(
            station_id="SYN-A", issue_time=T0, observations=self.observations
        )
        self.assertIsNone(row.features["rainfall_1d_mm"])
        self.assertEqual(0.0, row.features["rainfall_1d_coverage"])

    def test_no_available_observation_raises(self):
        with self.assertRaises(NoAvailableObservationError):
            build_features(
                station_id="SYN-A", issue_time=T0 - timedelta(days=30),
                observations=self.observations,
            )

    def test_overlapping_rainfall_raises(self):
        overlapping = [
            rain("SYN-A", T0 - timedelta(days=2), T0, 5.0),
            rain("SYN-A", T0 - timedelta(days=1), T0, 5.0),
        ]
        with self.assertRaises(ValueError):
            build_features(
                station_id="SYN-A", issue_time=T0,
                observations=self.observations, rainfall=overlapping,
            )

    def test_leakage_validator_catches_hand_built_row(self):
        row = FeatureRow(
            station_id="SYN-A",
            issue_time=T0,
            features={"distance_to_danger_m": 1.0},
            provenance=(
                ProvenanceEntry(
                    "station_observation", "SYN-A",
                    T0 + timedelta(hours=24), T0 + timedelta(hours=24),
                ),
            ),
        )
        with self.assertRaises(LeakageError):
            validate_no_leakage(row)

    def test_rows_to_matrix_preserves_none_and_order(self):
        row = build_features(
            station_id="SYN-A", issue_time=T0, observations=self.observations
        )
        matrix = rows_to_matrix([row], ["distance_to_danger_m", "rainfall_1d_mm"])
        self.assertEqual([[1.0, None]], matrix)


def example(station, when, label, region=None):
    """Synthetic fixture example (unit-test only)."""
    return PredictionExample(
        station_id=station, issue_time=when, label=label, region=region
    )


class SplitTests(unittest.TestCase):
    def test_chronological_split_purges_label_window(self):
        test_start = T0 + timedelta(days=10)
        examples = [
            example("SYN-A", T0, 0),
            example("SYN-A", test_start - timedelta(hours=12), 1),  # purged
            example("SYN-A", test_start, 1),
            example("SYN-A", test_start + timedelta(days=1), None),  # unlabelled
        ]
        split = chronological_split(examples, test_start=test_start)
        self.assertEqual(1, len(split.train))
        self.assertEqual(1, len(split.test))
        self.assertEqual(1, split.excluded_purged)
        self.assertEqual(1, split.excluded_unlabelled)
        self.assertLess(split.train[0].issue_time, split.test[0].issue_time)

    def test_chronological_split_with_validation(self):
        examples = [example("SYN-A", T0 + timedelta(days=d), d % 2) for d in range(30)]
        split = chronological_split(
            examples,
            validation_start=T0 + timedelta(days=10),
            test_start=T0 + timedelta(days=20),
        )
        self.assertTrue(split.train and split.validation and split.test)
        self.assertLess(
            max(e.issue_time for e in split.train),
            min(e.issue_time for e in split.validation),
        )
        self.assertLess(
            max(e.issue_time for e in split.validation),
            min(e.issue_time for e in split.test),
        )

    def test_station_holdout_is_spatial_and_chronological(self):
        test_start = T0 + timedelta(days=10)
        examples = [
            example("SYN-A", T0, 0),
            example("SYN-B", T0, 1),  # holdout, before cutoff: unused
            example("SYN-B", test_start + timedelta(days=1), 1),
            example("SYN-A", test_start + timedelta(days=1), 0),
        ]
        split = station_holdout_split(
            examples, holdout_station_ids={"SYN-B"}, test_start=test_start
        )
        self.assertEqual({"SYN-A"}, {e.station_id for e in split.train})
        self.assertEqual({"SYN-B"}, {e.station_id for e in split.test})
        self.assertEqual(1, len(split.train))
        self.assertEqual(1, len(split.test))

    def test_station_holdout_validation(self):
        examples = [example("SYN-A", T0, 0)]
        with self.assertRaises(ValueError):
            station_holdout_split(examples, holdout_station_ids={"SYN-Z"})
        with self.assertRaises(ValueError):
            station_holdout_split(examples, holdout_station_ids={"SYN-A"})


class GateTests(unittest.TestCase):
    def setUp(self):
        # Synthetic fixtures spanning two calendar years.
        self.examples = (
            [example("SYN-A", T0 + timedelta(days=d), 1) for d in range(3)]
            + [example("SYN-A", T0 + timedelta(days=400 + d), 1) for d in range(3)]
            + [example("SYN-B", T0 + timedelta(days=d), 0) for d in range(10)]
            + [example("SYN-B", T0, None)]
        )

    def test_imbalance_summary(self):
        summary = summarize_class_imbalance(self.examples)
        self.assertEqual(6, summary.positives)
        self.assertEqual(10, summary.negatives)
        self.assertEqual(1, summary.unlabelled)
        self.assertAlmostEqual(6 / 16, summary.prevalence)
        self.assertEqual(2, len(summary.positive_seasons))

    def test_gate_passes_with_stated_thresholds(self):
        config = ModellingGateConfig(
            min_positives=5, min_negatives=5, min_seasons=2,
            min_positive_seasons=2, min_label_coverage=0.9,
        )
        self.assertTrue(evaluate_modelling_gate(self.examples, config).passed)

    def test_gate_refuses_insufficient_positives_and_coverage(self):
        config = ModellingGateConfig(
            min_positives=100, min_negatives=5, min_seasons=2,
            min_label_coverage=0.99,
        )
        result = evaluate_modelling_gate(self.examples, config)
        self.assertFalse(result.passed)
        self.assertTrue(any("positives" in r for r in result.reasons))
        self.assertTrue(any("coverage" in r for r in result.reasons))

    def test_gate_refuses_single_season_positives(self):
        one_season = [example("SYN-A", T0 + timedelta(days=d), 1) for d in range(5)]
        one_season += [example("SYN-A", T0 + timedelta(days=d), 0) for d in range(5, 15)]
        config = ModellingGateConfig(
            min_positives=5, min_negatives=5, min_seasons=1, min_positive_seasons=2
        )
        result = evaluate_modelling_gate(one_season, config)
        self.assertFalse(result.passed)
        self.assertTrue(any("seasons containing positives" in r for r in result.reasons))


class BaselineAndModelTests(unittest.TestCase):
    def test_persistence_baseline_and_margin(self):
        baseline = DistanceToDangerBaseline()
        self.assertEqual(1, baseline.predict_observation(obs("SYN-A", T0, 10.0)))
        self.assertEqual(0, baseline.predict_observation(obs("SYN-A", T0, 9.5)))
        approaching = DistanceToDangerBaseline(margin_m=0.6)
        self.assertEqual(1, approaching.predict_observation(obs("SYN-A", T0, 9.5)))
        row = build_features(
            station_id="SYN-A", issue_time=T0,
            observations=[obs("SYN-A", T0, 9.5)],
        )
        self.assertEqual([0], baseline.predict([row]))
        self.assertEqual([-0.5], baseline.scores([row]))

    def test_adapter_gate_refusal_precedes_dependency_check(self):
        config = ModellingGateConfig(min_positives=10, min_negatives=10, min_seasons=2)
        with self.assertRaises(ModellingGateError):
            create_logistic_regression_pipeline(
                training_examples=[example("SYN-A", T0, 0)], gate_config=config
            )

    def test_adapter_dependency_error_or_unfitted_pipeline(self):
        # Synthetic fixtures only verify the factory contract; nothing is
        # fitted here regardless of whether sklearn is installed.
        examples = (
            [example("SYN-A", T0 + timedelta(days=d), 1) for d in range(3)]
            + [example("SYN-A", T0 + timedelta(days=400 + d), 0) for d in range(3)]
        )
        config = ModellingGateConfig(min_positives=3, min_negatives=3, min_seasons=2)
        try:
            pipeline = create_logistic_regression_pipeline(
                training_examples=examples, gate_config=config
            )
        except MissingDependencyError as exc:
            self.assertIn("scikit-learn", str(exc))
        else:  # sklearn present: pipeline must be unfitted
            self.assertEqual(
                ["imputer", "scaler", "logistic_regression"],
                [name for name, _ in pipeline.steps],
            )

    def test_training_matrix_rejects_unlabelled(self):
        with self.assertRaises(ValueError):
            training_matrix_and_labels(
                [example("SYN-A", T0, None)], ["distance_to_danger_m"]
            )


class MetricTests(unittest.TestCase):
    # Tiny synthetic arrays verifying arithmetic only.
    Y_TRUE = [1, 1, 0, 0, 1, 0]
    Y_PRED = [1, 0, 1, 0, 1, 0]

    def test_confusion_and_rates(self):
        cm = confusion_matrix(self.Y_TRUE, self.Y_PRED)
        self.assertEqual((2, 1, 2, 1),
                         (cm.true_positive, cm.false_positive,
                          cm.true_negative, cm.false_negative))
        self.assertAlmostEqual(2 / 3, precision_score(self.Y_TRUE, self.Y_PRED))
        self.assertAlmostEqual(2 / 3, recall_score(self.Y_TRUE, self.Y_PRED))
        self.assertAlmostEqual(2 / 3, f1_score(self.Y_TRUE, self.Y_PRED))

    def test_average_precision_known_values(self):
        self.assertAlmostEqual(1.0, average_precision([1, 0, 1], [0.9, 0.1, 0.8]))
        # Thresholds: 0.9 -> P=1,R=.5 ; 0.8 -> P=.5,R=.5 ; 0.1 -> P=2/3,R=1
        # AP = .5*1 + .5*(2/3) = 5/6
        self.assertAlmostEqual(5 / 6, average_precision([1, 0, 1], [0.9, 0.8, 0.1]))
        # Ties grouped: single threshold P=1/2, R=1 -> AP=0.5
        self.assertAlmostEqual(0.5, average_precision([1, 0], [0.5, 0.5]))

    def test_average_precision_undefined_without_positives(self):
        with self.assertRaises(ValueError):
            average_precision([0, 0], [0.1, 0.2])
        result = evaluate_binary([0, 0], [0.1, 0.2])
        self.assertIsNone(result.average_precision)

    def test_evaluate_binary_threshold(self):
        result = evaluate_binary(self.Y_TRUE, [0.9, 0.4, 0.8, 0.1, 0.7, 0.2])
        self.assertAlmostEqual(2 / 3, result.precision)
        self.assertIsNotNone(result.average_precision)


if __name__ == "__main__":
    unittest.main()
