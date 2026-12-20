"""Monitoring helper tests.

All numbers/timestamps below are SYNTHETIC UNIT-TEST FIXTURES ONLY.
They are not measurements from any running pipeline.
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from monitoring.metrics import (
    bucket_counts,
    consumer_lag,
    duplicate_rate,
    latency_summary,
    malformed_rate,
    message_quality_summary,
    percentile,
    rate,
    throughput_from_timestamps,
    throughput_per_second,
)
from monitoring.reliability import (
    ScenarioRecord,
    default_recovery_scenarios,
    evaluate_recovery,
    summarise_scenarios,
)

START = datetime(2026, 12, 20, tzinfo=timezone.utc)  # unit-test clock


class PercentileLatencyTests(unittest.TestCase):
    def test_percentile_linear_interpolation(self):
        values = [0.0, 10.0, 20.0, 30.0, 40.0]  # synthetic unit-test fixture
        self.assertEqual(percentile(values, 0), 0.0)
        self.assertEqual(percentile(values, 50), 20.0)
        self.assertEqual(percentile(values, 100), 40.0)
        self.assertAlmostEqual(percentile(values, 95), 38.0)

    def test_percentile_empty_and_invalid(self):
        self.assertIsNone(percentile([], 50))
        with self.assertRaises(ValueError):
            percentile([1.0], 101)

    def test_latency_summary_synthetic_fixture(self):
        summary = latency_summary([100.0, 200.0, 300.0])  # synthetic fixture
        self.assertEqual(summary.count, 3)
        self.assertEqual(summary.mean_ms, 200.0)
        self.assertEqual(summary.p50_ms, 200.0)
        self.assertAlmostEqual(summary.p95_ms, 290.0)

    def test_latency_summary_empty_is_none_not_zero(self):
        summary = latency_summary([])
        self.assertEqual(summary.count, 0)
        self.assertIsNone(summary.p95_ms)

    def test_latency_negative_rejected(self):
        with self.assertRaises(ValueError):
            latency_summary([-1.0])


class ThroughputTests(unittest.TestCase):
    def test_throughput_per_second(self):
        self.assertEqual(throughput_per_second(600, 60), 10.0)  # synthetic
        with self.assertRaises(ValueError):
            throughput_per_second(10, 0)
        with self.assertRaises(ValueError):
            throughput_per_second(-1, 10)

    def test_throughput_from_timestamps(self):
        stamps = [START + timedelta(seconds=s) for s in (0, 10, 20, 30)]
        self.assertAlmostEqual(throughput_from_timestamps(stamps), 0.1)
        self.assertIsNone(throughput_from_timestamps([START]))
        self.assertIsNone(throughput_from_timestamps([START, START]))

    def test_bucket_counts_deterministic(self):
        stamps = [START + timedelta(seconds=s) for s in (0, 30, 61, 119, 300)]
        self.assertEqual(
            bucket_counts(stamps, bucket_seconds=60, start=START),
            (2, 2, 0, 0, 0, 1),
        )
        self.assertEqual(bucket_counts([], bucket_seconds=60, start=START), ())
        with self.assertRaises(ValueError):
            bucket_counts([START - timedelta(seconds=1)], bucket_seconds=60, start=START)


class ConsumerLagTests(unittest.TestCase):
    def test_consumer_lag_synthetic_fixture(self):
        # Synthetic unit-test offsets only.
        summary = consumer_lag({0: (1000, 990), 1: (500, 500), 2: (200, 150)})
        self.assertEqual(summary.per_partition, {0: 10, 1: 0, 2: 50})
        self.assertEqual(summary.total_lag, 60)
        self.assertEqual(summary.max_partition_lag, 50)
        self.assertEqual(summary.partition_count, 3)

    def test_consumer_lag_empty(self):
        summary = consumer_lag({})
        self.assertEqual(summary.total_lag, 0)
        self.assertEqual(summary.partition_count, 0)

    def test_inconsistent_offsets_raise_not_clamp(self):
        with self.assertRaises(ValueError):
            consumer_lag({0: (100, 101)})
        with self.assertRaises(ValueError):
            consumer_lag({0: (-1, 0)})


class QualityRateTests(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(duplicate_rate(5, 100), 0.05)  # synthetic fixture
        self.assertEqual(malformed_rate(2, 100), 0.02)
        self.assertIsNone(rate(0, 0))
        with self.assertRaises(ValueError):
            rate(11, 10)

    def test_message_quality_summary_synthetic_fixture(self):
        summary = message_quality_summary(
            total_received=1000, duplicates=25, malformed=5, failed=10,
        )
        self.assertEqual(summary.accepted, 960)
        self.assertAlmostEqual(summary.duplicate_rate, 0.025)
        self.assertAlmostEqual(summary.malformed_rate, 0.005)
        self.assertAlmostEqual(summary.acceptance_rate, 0.96)

    def test_overlapping_counters_raise(self):
        with self.assertRaises(ValueError):
            message_quality_summary(total_received=10, duplicates=8, malformed=5)


class ReliabilityTests(unittest.TestCase):
    def test_default_scenarios_all_not_run(self):
        scenarios = default_recovery_scenarios()
        self.assertEqual(len(scenarios), 6)
        self.assertTrue(all(s.status == "not_run" for s in scenarios))
        names = {s.name for s in scenarios}
        self.assertIn("kafka_broker_restart", names)
        self.assertIn("malformed_message_quarantine", names)

    def test_evaluate_recovery_pass_synthetic_fixture(self):
        # Synthetic unit-test measurements only; no scenario was run.
        result = evaluate_recovery(
            "synthetic_unit_test_scenario",
            recovered=True, recovery_seconds=30, max_recovery_seconds=120,
            messages_expected=100, messages_present_after_recovery=100,
            duplicates_after_recovery=0,
        )
        self.assertTrue(result.passed)
        self.assertTrue(all(c.passed for c in result.checks))

    def test_evaluate_recovery_failures(self):
        loss = evaluate_recovery(
            "synthetic_unit_test_scenario",
            recovered=True, recovery_seconds=30, max_recovery_seconds=120,
            messages_expected=100, messages_present_after_recovery=97,
        )
        self.assertFalse(loss.passed)
        slow = evaluate_recovery(
            "synthetic_unit_test_scenario",
            recovered=True, recovery_seconds=999, max_recovery_seconds=120,
            messages_expected=100, messages_present_after_recovery=100,
        )
        self.assertFalse(slow.passed)
        unmeasured = evaluate_recovery(
            "synthetic_unit_test_scenario",
            recovered=True, recovery_seconds=None, max_recovery_seconds=120,
            messages_expected=100, messages_present_after_recovery=100,
        )
        self.assertFalse(unmeasured.passed)
        extra = evaluate_recovery(
            "synthetic_unit_test_scenario",
            recovered=True, recovery_seconds=10, max_recovery_seconds=120,
            messages_expected=100, messages_present_after_recovery=105,
            duplicates_after_recovery=5,
        )
        self.assertFalse(extra.passed)

    def test_scenario_record_requires_observation_for_result(self):
        with self.assertRaises(ValueError):
            ScenarioRecord(
                name="synthetic", component="kafka",
                injected_failure="synthetic", expected_behaviour="synthetic",
                observed_behaviour="", passed=True,
            )
        not_run = ScenarioRecord(
            name="synthetic", component="kafka",
            injected_failure="synthetic", expected_behaviour="synthetic",
            observed_behaviour="", passed=None,
        )
        self.assertEqual(not_run.status, "not_run")

    def test_summarise_scenarios(self):
        def record(passed):
            return ScenarioRecord(
                name="synthetic-unit-test", component="kafka",
                injected_failure="synthetic", expected_behaviour="synthetic",
                observed_behaviour="synthetic observation" if passed is not None else "",
                passed=passed,
            )

        summary = summarise_scenarios([record(True), record(False), record(None)])
        self.assertEqual((summary.passed, summary.failed, summary.not_run), (1, 1, 1))
        self.assertEqual(summary.pass_rate, 0.5)
        none_run = summarise_scenarios([record(None)])
        self.assertIsNone(none_run.pass_rate)


if __name__ == "__main__":
    unittest.main()
