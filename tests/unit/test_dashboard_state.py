"""Dashboard state/view-model tests.

All records below are SYNTHETIC UNIT-TEST FIXTURES ONLY. They are not
EA/NRFA data, not real stations/observations, and must never be
presented as such.
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dashboard.app import current_state, main, thresholds_from_env
from dashboard.state import (
    FreshnessStatus,
    FreshnessThresholds,
    classify_freshness,
    normalise_mode,
)
from dashboard.view_models import (
    build_dashboard_state,
    build_graph_evidence_view,
    build_prediction_view,
    build_rag_evidence_view,
    build_rainfall_view,
    DEFAULT_STATION_NAME,
    STUDY_REACH,
    build_station_threshold_view,
    empty_dashboard_state,
    sort_station_threshold_views,
)

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)  # unit-test clock


def synthetic_station(**overrides):
    """Synthetic unit-test fixture only — not a real station record."""
    record = {
        "station_id": "SYNTHETIC-UNIT-TEST-1",
        "station_name": "Synthetic unit-test station",
        "flow_m3s": 100.0,
        "water_level_m": 2.0,
        "datum": "station_datum",
        "bankfull_flow_m3s": 200.0,
        "qmed_flow_m3s": 150.0,
        "q05_flow_m3s": 90.0,
        "mode": "historical_replay",
        "observed_at": NOW - timedelta(days=30),
        "ingested_at": NOW - timedelta(minutes=5),
    }
    record |= overrides
    return record


class FreshnessClassificationTests(unittest.TestCase):
    def test_replay_is_never_live_even_when_recent(self):
        result = classify_freshness(
            "historical_replay", NOW - timedelta(minutes=1),
            NOW - timedelta(seconds=30), now=NOW,
        )
        self.assertEqual(result.status, FreshnessStatus.HISTORICAL_REPLAY)
        self.assertFalse(result.is_live)
        self.assertIn("not live", result.label)

    def test_synthetic_is_never_live(self):
        result = classify_freshness(
            "synthetic_test", NOW, NOW, now=NOW,
        )
        self.assertEqual(result.status, FreshnessStatus.SYNTHETIC_TEST)
        self.assertFalse(result.is_live)

    def test_no_observation_is_no_data(self):
        result = classify_freshness("live", None, NOW, now=NOW)
        self.assertEqual(result.status, FreshnessStatus.NO_DATA)

    def test_unknown_mode_cannot_be_live(self):
        for mode in (None, "", "operational", "real-time"):
            result = classify_freshness(mode, NOW, NOW, now=NOW)
            self.assertEqual(result.status, FreshnessStatus.NO_DATA, mode)
            self.assertFalse(result.is_live)

    def test_live_within_thresholds(self):
        result = classify_freshness(
            "live", NOW - timedelta(hours=1), NOW - timedelta(minutes=50), now=NOW,
        )
        self.assertEqual(result.status, FreshnessStatus.LIVE)
        self.assertTrue(result.is_live)

    def test_live_but_stale_is_delayed(self):
        result = classify_freshness(
            "live", NOW - timedelta(hours=10), NOW - timedelta(hours=9), now=NOW,
        )
        self.assertEqual(result.status, FreshnessStatus.DELAYED)

    def test_live_without_ingestion_timestamp_is_delayed(self):
        result = classify_freshness("live", NOW - timedelta(minutes=5), None, now=NOW)
        self.assertEqual(result.status, FreshnessStatus.DELAYED)

    def test_live_with_excess_ingestion_lag_is_delayed(self):
        result = classify_freshness(
            "live", NOW - timedelta(hours=2), NOW - timedelta(minutes=1),
            now=NOW,
            thresholds=FreshnessThresholds(
                live_max_age_seconds=3 * 3600,
                live_max_ingestion_lag_seconds=600,
            ),
        )
        self.assertEqual(result.status, FreshnessStatus.DELAYED)

    def test_future_observation_beyond_skew_is_delayed(self):
        result = classify_freshness(
            "live", NOW + timedelta(hours=2), NOW + timedelta(hours=2), now=NOW,
        )
        self.assertEqual(result.status, FreshnessStatus.DELAYED)

    def test_configurable_thresholds_change_outcome(self):
        observed = NOW - timedelta(hours=2)
        ingested = NOW - timedelta(hours=2) + timedelta(minutes=1)
        strict = classify_freshness(
            "live", observed, ingested, now=NOW,
            thresholds=FreshnessThresholds(live_max_age_seconds=3600),
        )
        lenient = classify_freshness(
            "live", observed, ingested, now=NOW,
            thresholds=FreshnessThresholds(live_max_age_seconds=4 * 3600),
        )
        self.assertEqual(strict.status, FreshnessStatus.DELAYED)
        self.assertEqual(lenient.status, FreshnessStatus.LIVE)

    def test_naive_timestamps_rejected(self):
        with self.assertRaises(ValueError):
            classify_freshness("live", datetime(2026, 12, 20, 12, 0), NOW, now=NOW)

    def test_invalid_thresholds_rejected(self):
        with self.assertRaises(ValueError):
            FreshnessThresholds(live_max_age_seconds=0)
        with self.assertRaises(ValueError):
            FreshnessThresholds(max_clock_skew_seconds=-1)

    def test_mode_aliases(self):
        self.assertEqual(normalise_mode("replay").value, "historical_replay")
        self.assertEqual(normalise_mode("unit_test").value, "synthetic_test")
        self.assertEqual(normalise_mode("nonsense").value, "unknown")


class ViewModelTests(unittest.TestCase):
    def test_station_below_bankfull_with_margin(self):
        view = build_station_threshold_view(synthetic_station(), now=NOW)
        self.assertEqual(view.status, "below_bankfull")
        self.assertEqual(view.margin_to_bankfull_m3s, 100.0)
        self.assertEqual(view.flow_to_bankfull_ratio, 0.5)
        self.assertEqual(view.qmed_flow_m3s, 150.0)
        self.assertEqual(view.freshness.status, FreshnessStatus.HISTORICAL_REPLAY)

    def test_station_above_bankfull(self):
        view = build_station_threshold_view(
            synthetic_station(flow_m3s=250.0), now=NOW,
        )
        self.assertEqual(view.status, "above_bankfull")
        self.assertEqual(view.margin_to_bankfull_m3s, -50.0)

    def test_missing_flow_is_unknown_never_zero(self):
        view = build_station_threshold_view(
            synthetic_station(flow_m3s=None), now=NOW,
        )
        self.assertEqual(view.status, "unknown")
        self.assertIsNone(view.flow_m3s)
        self.assertIsNone(view.margin_to_bankfull_m3s)

    def test_level_only_record_refuses_flow_comparison(self):
        # A level (m) is never compared against a flow threshold (m3/s).
        view = build_station_threshold_view(
            synthetic_station(flow_m3s=None, water_level_m=9.9), now=NOW,
        )
        self.assertEqual(view.status, "unknown")
        self.assertIsNone(view.margin_to_bankfull_m3s)
        self.assertTrue(any("Flow missing" in w for w in view.warnings))

    def test_sort_most_urgent_first_unknown_last(self):
        views = [
            build_station_threshold_view(synthetic_station(station_id="SYN-A"), now=NOW),
            build_station_threshold_view(
                synthetic_station(station_id="SYN-B", flow_m3s=300.0), now=NOW),
            build_station_threshold_view(
                synthetic_station(station_id="SYN-C", flow_m3s=None), now=NOW),
        ]
        ordered = [v.station_id for v in sort_station_threshold_views(views)]
        self.assertEqual(ordered, ["SYN-B", "SYN-A", "SYN-C"])

    def test_rainfall_unavailable_by_default(self):
        view = build_rainfall_view(now=NOW)
        self.assertFalse(view.available)
        self.assertIsNone(view.accumulation_mm)
        self.assertIn("EA rain gauges", view.reason)

    def test_rainfall_synthetic_fixture(self):
        # Synthetic unit-test fixture only.
        view = build_rainfall_view(
            {
                "accumulation_mm": 25.0, "window_hours": 24,
                "product": "synthetic-unit-test", "mode": "synthetic_test",
                "observed_at": NOW, "ingested_at": NOW,
            },
            now=NOW,
        )
        self.assertTrue(view.available)
        self.assertEqual(view.freshness.status, FreshnessStatus.SYNTHETIC_TEST)

    def test_prediction_gated_discards_probability(self):
        view = build_prediction_view(
            {"station_id": "SYNTHETIC-UNIT-TEST-1", "probability": 0.9},
            gated=True,
        )
        self.assertFalse(view.available)
        self.assertIsNone(view.probability)
        self.assertEqual(view.task, "next_water_day_bankfull_exceedance")
        self.assertEqual(view.station_name, DEFAULT_STATION_NAME)

    def test_prediction_ungated_requires_valid_probability(self):
        self.assertFalse(build_prediction_view({"probability": 1.5}, gated=False).available)
        ok = build_prediction_view({"probability": 0.25}, gated=False)
        self.assertTrue(ok.available)
        self.assertEqual(ok.probability, 0.25)

    def test_graph_empty_by_default_and_skips_incomplete(self):
        self.assertFalse(build_graph_evidence_view().available)
        view = build_graph_evidence_view([
            {"source": "SYN-A", "relation": "upstream_of", "target": "SYN-B",
             "evidence_ids": ["synthetic-unit-test"]},
            {"source": "SYN-C", "relation": "", "target": "SYN-D"},
        ])
        self.assertTrue(view.available)
        self.assertEqual(view.node_count, 2)
        self.assertEqual(len(view.relationships), 1)

    def test_rag_uncited_answer_suppressed(self):
        view = build_rag_evidence_view({"answer": "Synthetic unit-test answer."})
        self.assertEqual(view.status, "insufficient_evidence")
        self.assertIsNone(view.answer)

    def test_rag_cited_answer_and_unavailable_default(self):
        self.assertEqual(build_rag_evidence_view().status, "unavailable")
        view = build_rag_evidence_view({
            "answer": "Synthetic unit-test answer.",
            "configuration": "synthetic-unit-test",
            "citations": [{
                "title": "Synthetic unit-test report",
                "source_organisation": "Synthetic unit-test org",
                "url": "https://example.invalid/report",
            }],
        })
        self.assertEqual(view.status, "answered")
        self.assertTrue(view.citations[0].url_is_valid)

    def test_empty_dashboard_state_is_honest(self):
        state = empty_dashboard_state(now=NOW)
        self.assertTrue(state.is_empty)
        self.assertEqual(state.freshness.status, FreshnessStatus.NO_DATA)
        self.assertEqual(state.stations, ())
        self.assertFalse(state.prediction.available)
        self.assertEqual(state.rag.status, "unavailable")
        self.assertTrue(state.blockers)
        self.assertTrue(all(
            b.status in ("available", "restricted", "optional", "pending", "unknown")
            for b in state.blockers))
        self.assertEqual(state.default_station_name, "Bewdley")
        self.assertIn("Montford", state.study_reach)
        self.assertIn("Haw Bridge", STUDY_REACH)

    def test_overall_freshness_is_least_live_claim(self):
        live = synthetic_station(
            station_id="SYN-LIVE", mode="live",
            observed_at=NOW - timedelta(minutes=10),
            ingested_at=NOW - timedelta(minutes=5),
        )
        replay = synthetic_station(station_id="SYN-REPLAY")
        state = build_dashboard_state([live, replay], now=NOW)
        self.assertEqual(state.freshness.status, FreshnessStatus.HISTORICAL_REPLAY)
        self.assertFalse(state.freshness.is_live)


class AppHelperTests(unittest.TestCase):
    def test_current_state_has_no_fake_rows(self):
        state = current_state()
        self.assertEqual(state.stations, ())
        self.assertFalse(state.rainfall.available)
        self.assertFalse(state.freshness.is_live)

    def test_thresholds_from_env_fallbacks(self):
        defaults = FreshnessThresholds()
        parsed = thresholds_from_env({
            "DASHBOARD_LIVE_MAX_AGE_SECONDS": "7200",
            "DASHBOARD_LIVE_MAX_INGESTION_LAG_SECONDS": "not-a-number",
            "DASHBOARD_MAX_CLOCK_SKEW_SECONDS": "-5",
        })
        self.assertEqual(parsed.live_max_age_seconds, 7200)
        self.assertEqual(
            parsed.live_max_ingestion_lag_seconds,
            defaults.live_max_ingestion_lag_seconds,
        )
        self.assertEqual(parsed.max_clock_skew_seconds, defaults.max_clock_skew_seconds)

    def test_help_exits_zero_without_streamlit(self):
        self.assertEqual(main(["--help"]), 0)


if __name__ == "__main__":
    unittest.main()
