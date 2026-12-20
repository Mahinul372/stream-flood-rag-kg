"""Cross-component contract tests.

ALL records below are SYNTHETIC UNIT-TEST FIXTURES ONLY. They verify that the
source-agnostic interfaces agree with each other; they are not FFWC, NASA, or
ReliefWeb data and must never support research claims.
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import DataMode, EventEnvelope
from dashboard import classify_freshness
from dashboard.view_models import build_station_danger_view
from ingestion import replay_event
from knowledge_graph import Edge, InMemoryGraph, Node, NodeLabel, Provenance, RelationshipType
from prediction import StationObservation, build_features, make_label
from rag import (
    Evidence,
    ExtractiveAnswerComposer,
    GraphEdge,
    GraphNode,
    InMemoryGraphRetriever,
    InMemorySqlEvidenceRetriever,
    InMemoryVectorRetriever,
    RetrievalConfig,
    SourceKind,
    StructuredRecord,
    build_all_configurations,
)
from streaming import Consumer, ConsumeStatus, InMemoryProducer, RIVER_OBSERVATIONS
from warehouse.validation import validate_observation_times

UTC = timezone.utc
T0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)  # synthetic fixture time


def synthetic_river_event() -> EventEnvelope:
    return EventEnvelope(
        source="synthetic_unit_test_source",
        source_record_id="synthetic-record-1",
        event_type="river_observation",
        observed_at=T0,
        ingested_at=T0 + timedelta(minutes=5),
        data_mode=DataMode.SYNTHETIC_TEST,
        payload={
            "station_id": "SYN-A",
            "station_name": "Synthetic fixture station",
            "river_name": "Synthetic fixture river",
            "water_level_m": 9.5,
            "danger_level_m": 10.0,
            "datum": "mMSL",
        },
        provenance="synthetic unit-test fixture; not a real observation",
        licence_note="synthetic fixture; no source licence applies",
    )


class CrossComponentContractTests(unittest.TestCase):
    def test_event_streaming_warehouse_dashboard_prediction_graph_agree(self) -> None:
        event = synthetic_river_event()

        producer = InMemoryProducer()
        producer.publish_event(event)
        self.assertEqual((event,), producer.messages_on(RIVER_OBSERVATIONS))

        handled: list[EventEnvelope] = []
        consumer = Consumer(handled.append, sleeper=lambda _: None)
        result = consumer.handle(event.to_json(), topic=RIVER_OBSERVATIONS)
        self.assertEqual(ConsumeStatus.PROCESSED, result.status)
        self.assertEqual([event], handled)
        self.assertEqual(
            ConsumeStatus.DUPLICATE,
            consumer.handle(event.to_json(), topic=RIVER_OBSERVATIONS).status,
        )

        # Canonical mode strings must be accepted by warehouse validation.
        validate_observation_times(
            event.observed_at, event.ingested_at, event.data_mode.value
        )

        station_view = build_station_danger_view(
            {
                **event.payload,
                "mode": event.data_mode.value,
                "observed_at": event.observed_at,
                "ingested_at": event.ingested_at,
            },
            now=event.ingested_at,
        )
        self.assertEqual("below_danger", station_view.status)
        self.assertEqual(0.5, station_view.margin_m)
        self.assertEqual("synthetic_test", station_view.freshness.status.value)

        current = StationObservation(
            station_id="SYN-A",
            observed_at=T0,
            available_at=T0 + timedelta(minutes=5),
            water_level_m=9.5,
            danger_level_m=10.0,
            datum="mMSL",
            source="synthetic fixture",
        )
        future = StationObservation(
            station_id="SYN-A",
            observed_at=T0 + timedelta(hours=24),
            available_at=T0 + timedelta(hours=24, minutes=5),
            water_level_m=10.1,
            danger_level_m=10.0,
            datum="mMSL",
            source="synthetic fixture",
        )
        features = build_features(
            station_id="SYN-A",
            issue_time=T0 + timedelta(minutes=5),
            observations=[current, future],
        )
        self.assertEqual(0.5, features.features["distance_to_danger_m"])
        label = make_label(
            [current, future], station_id="SYN-A", issue_time=T0
        )
        self.assertEqual(1, label.label)

        graph = InMemoryGraph()
        station = Node(
            NodeLabel.RIVER_STATION,
            {"station_id": "SYN-A", "station_name": "Synthetic fixture station"},
        )
        condition = Node(
            NodeLabel.OBSERVED_CONDITION,
            {
                "condition_id": "synthetic-condition-1",
                "station_id": "SYN-A",
                "observed_at": T0,
                "evidence_ref": event.event_id,
                "water_level_m": 9.5,
                "danger_level_m": 10.0,
                "datum": "mMSL",
                "margin_to_danger_m": 0.5,
                "ingestion_mode": event.data_mode.value,
            },
        )
        graph.add_edge(
            Edge(
                RelationshipType.OBSERVED_AT,
                condition,
                station,
                Provenance(
                    source_id="synthetic_unit_test_source",
                    source_timestamp=T0,
                    evidence_ref=event.event_id,
                    ingestion_mode=event.data_mode.value,
                ),
            )
        )
        # Synthetic conditions are excluded from research-style graph queries.
        self.assertEqual([], graph.stations_approaching_danger(1.0, T0))

    def test_replay_mode_is_never_live_across_components(self) -> None:
        original = EventEnvelope(
            source="synthetic_unit_test_source",
            source_record_id="synthetic-replay-source",
            event_type="river_observation",
            observed_at=T0,
            ingested_at=T0 + timedelta(minutes=5),
            data_mode=DataMode.SYNTHETIC_TEST,
            payload={
                "station_id": "SYN-A",
                "water_level_m": 9.5,
                "danger_level_m": 10.0,
                "datum": "mMSL",
            },
            provenance="synthetic unit-test fixture",
            licence_note="synthetic fixture",
        )
        # Synthetic data cannot be laundered into historical replay.
        with self.assertRaises(ValueError):
            replay_event(original, ingested_at=T0 + timedelta(days=30))

        assessment = classify_freshness(
            "historical_replay",
            T0,
            T0 + timedelta(days=30),
            now=T0 + timedelta(days=30),
        )
        self.assertEqual("historical_replay", assessment.status.value)
        self.assertFalse(assessment.is_live)
        validate_observation_times(T0, T0 + timedelta(days=30), "historical_replay")

    def test_four_rag_configurations_share_evidence_contract(self) -> None:
        vector = InMemoryVectorRetriever(
            [
                Evidence(
                    "synthetic-vector-1",
                    SourceKind.VECTOR,
                    "Synthetic fixture station level evidence",
                    station_id="SYN-A",
                    timestamp=T0,
                )
            ],
            scoring="lexical",
        )
        sql = InMemorySqlEvidenceRetriever(
            [
                StructuredRecord(
                    evidence_id="synthetic-sql-1",
                    text="Synthetic fixture station level record",
                    station_id="SYN-A",
                    timestamp=T0,
                    fields={"water_level_m": "9.5"},
                )
            ]
        )
        graph = InMemoryGraphRetriever(
            nodes=[
                GraphNode(
                    "synthetic-station",
                    "Station",
                    "synthetic fixture station",
                    station_id="SYN-A",
                    evidence_ids=("synthetic-graph-1",),
                )
            ],
            edges=[],
            evidence=[
                Evidence(
                    "synthetic-graph-1",
                    SourceKind.GRAPH,
                    "Synthetic fixture station graph evidence",
                    station_id="SYN-A",
                    timestamp=T0,
                )
            ],
        )
        configs = build_all_configurations(vector=vector, sql=sql, graph=graph)
        kinds = {
            config: {
                item.source_kind
                for item in retriever.retrieve(
                    "synthetic fixture station level", top_k=10
                )
            }
            for config, retriever in configs.items()
        }
        self.assertEqual({SourceKind.VECTOR}, kinds[RetrievalConfig.A_VECTOR])
        self.assertEqual(
            {SourceKind.VECTOR, SourceKind.SQL},
            kinds[RetrievalConfig.B_VECTOR_SQL],
        )
        self.assertEqual(
            {SourceKind.VECTOR, SourceKind.GRAPH},
            kinds[RetrievalConfig.C_VECTOR_GRAPH],
        )
        self.assertEqual(
            {SourceKind.VECTOR, SourceKind.SQL, SourceKind.GRAPH},
            kinds[RetrievalConfig.D_FULL_HYBRID],
        )

        evidence = configs[RetrievalConfig.D_FULL_HYBRID].retrieve(
            "synthetic fixture station level", top_k=10
        )
        answer = ExtractiveAnswerComposer().compose(
            "What does the synthetic fixture say?", evidence
        )
        self.assertTrue(answer.sufficient)
        self.assertEqual(len(evidence), len(answer.citations))


if __name__ == "__main__":
    unittest.main()
