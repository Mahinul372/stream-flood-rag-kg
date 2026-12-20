"""Cross-component contract tests for the River Severn system.

All fixtures are SYNTHETIC unit-test data only. They verify that the
owned components' interfaces agree with each other — event envelope,
streaming producer/consumer, warehouse validation, dashboard view
models and monitoring helpers. They are not EA/NRFA data and must
never support research claims.

Prediction, knowledge-graph and RAG interfaces are parallel work;
their contracts are exercised by their own test files, and the
coordinator can extend this file once those interfaces land.
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import DataMode, EventEnvelope  # noqa: E402
from dashboard import classify_freshness  # noqa: E402
from dashboard.view_models import (  # noqa: E402
    DEFAULT_STATION_NAME,
    build_dashboard_state,
    build_station_threshold_view,
)
from monitoring.metrics import message_quality_summary  # noqa: E402
from streaming import (  # noqa: E402
    Consumer,
    ConsumeStatus,
    InMemoryProducer,
    RIVER_OBSERVATIONS,
)
from warehouse.validation import (  # noqa: E402
    above_threshold,
    in_prediction_scope,
    margin_to_threshold_m3s,
    validate_observation_times,
    validate_threshold,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)  # synthetic instant


def synthetic_river_event(mode=DataMode.HISTORICAL_REPLAY) -> EventEnvelope:
    """Synthetic fixture only — invented station and values."""
    return EventEnvelope(
        source="unit_test_fixture_source",
        source_record_id="unit-test-severn-record-1",
        event_type="river_observation",
        observed_at=T0,
        published_at=T0 + timedelta(minutes=15),
        ingested_at=T0 + timedelta(days=30),
        data_mode=mode,
        payload={
            "station_id": "SYNTHETIC-STATION-1",
            "station_name": "Synthetic unit-test station",
            "river_name": "River Severn",
            "flow_m3s": 100.0,
            "water_level_m": 2.0,
            "datum": "station_datum",
            "bankfull_flow_m3s": 200.0,
            "qmed_flow_m3s": 150.0,
            "q05_flow_m3s": 90.0,
            "water_day": "2026-01-01",
            "is_tidal": False,
        },
        provenance="unit-test fixture; historical replay of invented data",
        licence_note="unit-test fixture; no licence applies",
    )


class CrossComponentContractTests(unittest.TestCase):
    def test_event_streaming_warehouse_dashboard_agree(self) -> None:
        event = synthetic_river_event()
        payload = event.payload

        # Streaming: producer routes by event type; consumer dedups.
        producer = InMemoryProducer()
        topic = producer.publish_event(event)
        self.assertEqual(topic, RIVER_OBSERVATIONS)
        self.assertEqual(len(producer.messages), 1)
        self.assertEqual(producer.messages[0][0], RIVER_OBSERVATIONS)

        handled = []
        consumer = Consumer(handler=handled.append)
        first = consumer.handle(event.to_json(), topic=RIVER_OBSERVATIONS)
        second = consumer.handle(event.to_json(), topic=RIVER_OBSERVATIONS)
        self.assertEqual(first.status, ConsumeStatus.PROCESSED)
        self.assertEqual(second.status, ConsumeStatus.DUPLICATE)
        self.assertEqual(len(handled), 1)
        self.assertEqual(handled[0].event_id, event.event_id)

        # Warehouse validation agrees with the payload contract.
        validate_observation_times(
            event.observed_at, event.ingested_at, event.data_mode.value)
        for threshold_type, field in (
                ("bankfull", "bankfull_flow_m3s"),
                ("qmed", "qmed_flow_m3s"),
                ("q05", "q05_flow_m3s")):
            validate_threshold(threshold_type, payload[field])
        self.assertFalse(above_threshold(payload["flow_m3s"],
                                         payload["bankfull_flow_m3s"]))
        self.assertTrue(above_threshold(payload["flow_m3s"],
                                        payload["q05_flow_m3s"]))
        self.assertEqual(
            margin_to_threshold_m3s(payload["flow_m3s"],
                                    payload["bankfull_flow_m3s"]),
            100.0,
        )
        self.assertTrue(in_prediction_scope(payload["is_tidal"]))
        self.assertFalse(in_prediction_scope(True))  # tidal reach excluded

        # Dashboard view model consumes the same record shape.
        record = dict(payload)
        record["mode"] = event.data_mode.value
        record["observed_at"] = event.observed_at
        record["ingested_at"] = event.ingested_at
        view = build_station_threshold_view(record, now=event.ingested_at)
        self.assertEqual(view.status, "below_bankfull")
        self.assertEqual(view.margin_to_bankfull_m3s, 100.0)
        self.assertEqual(view.flow_to_bankfull_ratio, 0.5)
        self.assertFalse(view.freshness.is_live)  # replay is never live

        state = build_dashboard_state([record], now=event.ingested_at)
        self.assertEqual(state.default_station_name, DEFAULT_STATION_NAME)
        self.assertEqual(DEFAULT_STATION_NAME, "Bewdley")
        self.assertIn("Montford", state.study_reach)
        self.assertFalse(state.prediction.available)  # results pending

        # Monitoring summary over the consumer counters.
        summary = message_quality_summary(
            total_received=2, duplicates=1, malformed=0)
        self.assertEqual(summary.duplicate_rate, 0.5)

    def test_replay_mode_is_never_live_across_components(self) -> None:
        event = synthetic_river_event()
        freshness = classify_freshness(
            event.data_mode.value, event.observed_at, event.ingested_at,
            now=event.ingested_at,
        )
        self.assertFalse(freshness.is_live)
        self.assertEqual(freshness.status.value, "historical_replay")
        # The envelope itself refuses to relabel replay as live.
        with self.assertRaises(Exception):
            synthetic_river_event(mode=DataMode.LIVE)


if __name__ == "__main__":
    unittest.main()
