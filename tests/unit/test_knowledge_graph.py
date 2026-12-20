"""Knowledge-graph tests: guards, traversal, Cypher parameterization.

All fixtures are SYNTHETIC UNIT-TEST data, explicitly labelled as such.
No real station, coordinate, flood event, report, or history is asserted.
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from knowledge_graph import (  # noqa: E402
    Edge,
    GraphGuardError,
    InMemoryGraph,
    Node,
    NodeLabel,
    Provenance,
    RelationshipType,
    constraint_statements,
    merge_node,
    merge_relationship,
    nearby_historical_conditions,
    reports_for_affected_areas,
    station_context,
    stations_approaching_danger,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)  # synthetic fixture instant
PROV = Provenance(source_id="synthetic_test_source",
                  source_timestamp=T0,
                  evidence_ref="synthetic-unit-test-fixture",
                  ingestion_mode="synthetic_test")


def station(sid: str, with_coords: bool = False) -> Node:
    props = {"station_id": sid, "station_name": f"SYNTHETIC station {sid}"}
    if with_coords:
        # Synthetic coordinates for guard/traversal mechanics only.
        props.update({"latitude": 0.0, "longitude": 0.0,
                      "coordinate_evidence": "synthetic-unit-test-fixture"})
    return Node(NodeLabel.RIVER_STATION, props)


def condition(cid: str, station_id: str, margin: float | None,
              when: datetime = T0, synthetic: bool = False) -> Node:
    props = {"condition_id": cid, "station_id": station_id, "observed_at": when,
             "evidence_ref": "synthetic-unit-test-fixture",
             "ingestion_mode": "synthetic_test" if synthetic else "historical_replay"}
    if margin is not None:
        props.update({"water_level_m": 10.0 - margin, "danger_level_m": 10.0,
                      "datum": "mMSL", "margin_to_danger_m": margin})
    return Node(NodeLabel.OBSERVED_CONDITION, props)


class GuardTests(unittest.TestCase):
    def test_unsupported_endpoint_pair_rejected(self) -> None:
        river = Node(NodeLabel.RIVER, {"river_id": "SYN-R", "river_name": "SYNTHETIC river"})
        edge = Edge(RelationshipType.OBSERVED_AT, river, station("SYN-1"), PROV)
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_edge(edge)

    def test_self_edge_rejected(self) -> None:
        s = station("SYN-1", with_coords=True)
        edge = Edge(RelationshipType.NEARBY_STATION, s, station("SYN-1", True), PROV,
                    {"distance_km": 1.0, "distance_method": "synthetic",
                     "coordinates_verified": True})
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_edge(edge)

    def test_edge_without_provenance_rejected(self) -> None:
        river = Node(NodeLabel.RIVER, {"river_id": "SYN-R", "river_name": "SYNTHETIC river"})
        edge = Edge(RelationshipType.STATION_ON_RIVER, station("SYN-1"), river, None)
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_edge(edge)
        naive = Provenance("synthetic", datetime(2026, 1, 1), "synthetic-evidence")
        edge2 = Edge(RelationshipType.STATION_ON_RIVER, station("SYN-1"), river, naive)
        with self.assertRaises(GraphGuardError):  # naive source timestamp
            InMemoryGraph().add_edge(edge2)

    def test_nearby_requires_distance_method_and_verified_coords(self) -> None:
        a, b = station("SYN-1", True), station("SYN-2", True)
        for props in (
            {},  # nothing
            {"distance_km": 5.0},  # no method
            {"distance_km": 5.0, "distance_method": "synthetic"},  # unverified
            {"distance_km": -1.0, "distance_method": "synthetic",
             "coordinates_verified": True},  # non-positive distance
        ):
            with self.subTest(props=props), self.assertRaises(GraphGuardError):
                InMemoryGraph().add_edge(
                    Edge(RelationshipType.NEARBY_STATION, a, b, PROV, props))
        # Verified flag but stations carry no provenanced coordinates.
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_edge(Edge(
                RelationshipType.NEARBY_STATION, station("SYN-3"), station("SYN-4"),
                PROV, {"distance_km": 5.0, "distance_method": "synthetic",
                       "coordinates_verified": True}))
        # Fully specified synthetic nearby edge is accepted.
        graph = InMemoryGraph()
        graph.add_edge(Edge(
            RelationshipType.NEARBY_STATION, a, b, PROV,
            {"distance_km": 5.0, "distance_method": "synthetic haversine",
             "coordinates_verified": True}))
        self.assertEqual(1, len(graph.edges))

    def test_station_coordinates_require_evidence(self) -> None:
        bad = Node(NodeLabel.RIVER_STATION,
                   {"station_id": "SYN-9", "station_name": "SYNTHETIC",
                    "latitude": 0.0, "longitude": 0.0})
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_node(bad)
        # Absent coordinates are fine (the real audited state).
        InMemoryGraph().add_node(station("SYN-9"))

    def test_condition_margin_requires_level_danger_and_datum(self) -> None:
        bad = Node(NodeLabel.OBSERVED_CONDITION,
                   {"condition_id": "SYN-C", "station_id": "SYN-1",
                    "observed_at": T0, "evidence_ref": "synthetic",
                    "margin_to_danger_m": 0.5})  # no level/danger/datum
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_node(bad)

    def test_observed_at_station_must_match(self) -> None:
        edge = Edge(RelationshipType.OBSERVED_AT,
                    condition("SYN-C1", "SYN-OTHER", 1.0), station("SYN-1"), PROV)
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_edge(edge)

    def test_relevant_report_requires_derived_evidence(self) -> None:
        bad = Node(NodeLabel.FLOOD_REPORT,
                   {"report_id": "SYN-REP", "title": "SYNTHETIC report",
                    "source_org": "SYNTHETIC org", "evidence_ref": "synthetic",
                    "jamuna_relevance": "relevant"})
        with self.assertRaises(GraphGuardError):
            InMemoryGraph().add_node(bad)


class TraversalAndQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        # Synthetic graph: two stations on a synthetic river in a synthetic
        # location, one synthetic flood event documented by a synthetic report.
        self.graph = InMemoryGraph()
        self.s1, self.s2 = station("SYN-1", True), station("SYN-2", True)
        self.river = Node(NodeLabel.RIVER,
                          {"river_id": "SYN-R", "river_name": "SYNTHETIC river"})
        self.loc = Node(NodeLabel.LOCATION,
                        {"location_id": "SYN-L", "location_name": "SYNTHETIC district",
                         "admin_level": "district"})
        self.event = Node(NodeLabel.FLOOD_EVENT,
                          {"event_id": "SYN-E", "started_at": T0,
                           "evidence_ref": "synthetic-unit-test-fixture"})
        self.report = Node(NodeLabel.FLOOD_REPORT,
                           {"report_id": "SYN-REP", "title": "SYNTHETIC report",
                            "source_org": "SYNTHETIC org",
                            "evidence_ref": "synthetic-unit-test-fixture",
                            "jamuna_relevance": "relevant",
                            "relevance_method": "manual_screening",
                            "relevance_evidence": "synthetic snippet"})
        g = self.graph
        g.add_edge(Edge(RelationshipType.STATION_ON_RIVER, self.s1, self.river, PROV))
        g.add_edge(Edge(RelationshipType.STATION_ON_RIVER, self.s2, self.river, PROV))
        g.add_edge(Edge(RelationshipType.LOCATED_IN, self.s1, self.loc, PROV))
        g.add_edge(Edge(RelationshipType.LOCATED_IN, self.event, self.loc, PROV))
        g.add_edge(Edge(RelationshipType.EXPERIENCED_FLOOD, self.s1, self.event, PROV))
        g.add_edge(Edge(RelationshipType.DOCUMENTS_EVENT, self.report, self.event, PROV))
        g.add_edge(Edge(RelationshipType.NEARBY_STATION, self.s1, self.s2, PROV,
                        {"distance_km": 5.0, "distance_method": "synthetic haversine",
                         "coordinates_verified": True}))
        # Conditions: SYN-1 approaching danger, SYN-2 comfortable, plus a
        # synthetic-mode condition that queries must exclude.
        g.add_edge(Edge(RelationshipType.OBSERVED_AT,
                        condition("SYN-C1", "SYN-1", 0.4), self.s1, PROV))
        g.add_edge(Edge(RelationshipType.OBSERVED_AT,
                        condition("SYN-C2", "SYN-2", 3.0), self.s2, PROV))
        g.add_edge(Edge(RelationshipType.OBSERVED_AT,
                        condition("SYN-C3", "SYN-2", 0.1, synthetic=True),
                        self.s2, PROV))

    def test_multi_hop_traversal_and_path(self) -> None:
        reached = {n.node_id for n in self.graph.traverse(self.report, max_depth=2)}
        self.assertIn("SYN-E", reached)    # report -> event
        self.assertIn("SYN-L", reached)    # event -> location (2 hops)
        self.assertIn("SYN-1", reached)    # event -> station (2 hops)
        path = self.graph.find_path(self.report, self.river)
        self.assertEqual(["SYN-REP", "SYN-E", "SYN-1", "SYN-R"],
                         [n.node_id for n in path])

    def test_stations_approaching_danger_excludes_synthetic(self) -> None:
        rows = self.graph.stations_approaching_danger(1.0, T0 + timedelta(days=1))
        self.assertEqual(["SYN-1"], [r["station_id"] for r in rows])

    def test_nearby_historical_conditions(self) -> None:
        rows = self.graph.nearby_historical_conditions(
            "SYN-1", 10.0, T0 - timedelta(days=1), T0 + timedelta(days=1))
        self.assertEqual(["SYN-2"], [r["station_id"] for r in rows])
        self.assertEqual([], self.graph.nearby_historical_conditions(
            "SYN-1", 1.0, T0 - timedelta(days=1), T0 + timedelta(days=1)))

    def test_reports_for_affected_areas(self) -> None:
        rows = self.graph.reports_for_affected_areas(
            "SYNTHETIC district", T0 - timedelta(days=1), T0 + timedelta(days=1))
        self.assertEqual(["SYN-REP"], [r["report_id"] for r in rows])
        self.assertEqual([], self.graph.reports_for_affected_areas(
            "SYNTHETIC elsewhere", T0 - timedelta(days=1), T0 + timedelta(days=1)))


class CypherBuilderTests(unittest.TestCase):
    SENTINEL = "SYNTHETIC-SENTINEL-'; DROP //"

    def test_constraints_cover_all_labels(self) -> None:
        joined = "\n".join(constraint_statements())
        for label in ("RiverStation", "River", "Location", "FloodEvent",
                      "FloodReport", "ObservedCondition"):
            self.assertIn(f"FOR (n:{label})", joined)
        self.assertIn("IS UNIQUE", joined)

    def test_merge_node_parameterizes_values(self) -> None:
        node = Node(NodeLabel.RIVER_STATION,
                    {"station_id": self.SENTINEL, "station_name": self.SENTINEL})
        query, params = merge_node(node)
        self.assertNotIn(self.SENTINEL, query)
        self.assertIn("$node_id", query)
        self.assertIn("$properties", query)
        self.assertEqual(self.SENTINEL, params["node_id"])

    def test_merge_relationship_parameterizes_and_carries_provenance(self) -> None:
        river = Node(NodeLabel.RIVER,
                     {"river_id": self.SENTINEL, "river_name": "SYNTHETIC river"})
        edge = Edge(RelationshipType.STATION_ON_RIVER, station("SYN-1"), river, PROV)
        query, params = merge_relationship(edge)
        self.assertNotIn(self.SENTINEL, query)
        self.assertIn("STATION_ON_RIVER", query)  # whitelisted type token only
        for key in ("provenance_source_id", "provenance_source_timestamp",
                    "provenance_evidence_ref", "provenance_ingestion_mode"):
            self.assertIn(key, params["properties"])

    def test_query_builders_parameterize_user_values(self) -> None:
        builders = [
            stations_approaching_danger(0.5, T0),
            nearby_historical_conditions(self.SENTINEL, 10.0, T0, T0),
            reports_for_affected_areas(self.SENTINEL, T0, T0),
            station_context(self.SENTINEL),
        ]
        for query, params in builders:
            self.assertNotIn(self.SENTINEL, query)
            self.assertIn("$", query)
        self.assertEqual(self.SENTINEL, builders[1][1]["station_id"])
        self.assertEqual(self.SENTINEL, builders[2][1]["location_name"])

    def test_query_builders_reject_bad_arguments(self) -> None:
        with self.assertRaises(GraphGuardError):
            stations_approaching_danger(-1.0, T0)
        with self.assertRaises(GraphGuardError):
            nearby_historical_conditions("SYN-1", 0.0, T0, T0)
        with self.assertRaises(GraphGuardError):
            reports_for_affected_areas("SYNTHETIC", T0, T0 - timedelta(days=1))
        with self.assertRaises(GraphGuardError):
            station_context("SYN-1", limit=0)

    def test_cypher_files_present_and_parameterized(self) -> None:
        cypher_dir = ROOT / "knowledge_graph" / "cypher"
        files = {p.name: p.read_text(encoding="utf-8")
                 for p in sorted(cypher_dir.glob("*.cypher"))}
        self.assertEqual(
            ["001_constraints_indexes.cypher", "002_merge_templates.cypher",
             "003_queries.cypher"], sorted(files))
        joined = "\n".join(files.values())
        for token in ("CREATE CONSTRAINT", "IS UNIQUE", "MERGE",
                      "$station_id", "$max_margin_m", "$location_name",
                      "NEARBY_STATION", "DOCUMENTS_EVENT",
                      "synthetic_test"):
            self.assertIn(token, joined, token)
        # No guessed source endpoint in graph artifacts.
        self.assertNotIn("api.ffwc", joined.lower())


if __name__ == "__main__":
    unittest.main()
