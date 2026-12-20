"""River Severn knowledge-graph seed / guard / Cypher tests."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2026, 12, 20, tzinfo=timezone.utc)

from knowledge_graph import (  # noqa: E402
    GraphGuardError,
    Node,
    NodeLabel,
    Provenance,
    RelationshipType,
    constraint_statements,
    load_graph,
    load_seed,
    stations_above_typical_range,
    station_context,
    validate_node,
)
from knowledge_graph.schema import Edge  # noqa: E402


class SeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.seed = load_seed()
        cls.graph = load_graph()

    def test_seed_counts_and_labels(self) -> None:
        labels = {}
        for node in self.seed["nodes"]:
            labels[node["label"]] = labels.get(node["label"], 0) + 1
        self.assertEqual(9, labels["RiverStation"])
        self.assertEqual(17, labels["FloodArea"])
        self.assertEqual(3, labels["WarningLevel"])
        self.assertGreaterEqual(labels["FloodReport"], 20)
        self.assertGreaterEqual(len(self.seed["edges"]), 100)

    def test_every_edge_has_provenance(self) -> None:
        for edge in self.seed["edges"]:
            provenance = edge["provenance"]
            self.assertTrue(provenance["source_id"], edge)
            self.assertTrue(provenance["evidence_ref"], edge)
            self.assertTrue(provenance["source_timestamp"], edge)
            if edge["properties"].get("derived"):
                self.assertTrue(
                    edge["properties"].get("method")
                    or edge["properties"].get("distance_method"), edge)

    def test_named_stations_present_with_ea_facts(self) -> None:
        names = {n.properties["station_name"] for n in self.graph.nodes
                 if n.label is NodeLabel.RIVER_STATION}
        self.assertEqual(
            {"Montford", "Welsh Bridge", "Buildwas", "Bridgnorth", "Bewdley",
             "Worcester (Barbourne)", "Saxons Lode", "Mythe Bridge",
             "Haw Bridge"}, names)
        bewdley = self.graph.get(NodeLabel.RIVER_STATION, "2001")
        self.assertEqual(3.3, bewdley.properties["typical_range_high_m"])
        self.assertIn("environment.data.gov.uk",
                      bewdley.properties["coordinate_evidence"])

    def test_downstream_order(self) -> None:
        self.assertEqual(
            ["2077", "2134", "2180", "2001", "2642", "2032", "2087", "2057"],
            self.graph.downstream_stations("2005"))

    def test_bewdley_flood_areas(self) -> None:
        areas = self.graph.flood_areas_for_station("2001")
        self.assertEqual(
            ["031FWFSE340", "031FWFSE350", "031FWFSE360", "031FWFSE370"],
            [a["flood_area_id"] for a in areas])
        self.assertTrue(all(a["method"] for a in areas))

    def test_seed_csv_views_exist(self) -> None:
        nodes = (ROOT / "knowledge_graph" / "nodes.csv").read_text(
            encoding="utf-8").strip().splitlines()
        edges = (ROOT / "knowledge_graph" / "edges.csv").read_text(
            encoding="utf-8").strip().splitlines()
        self.assertEqual(len(self.seed["nodes"]) + 1, len(nodes))
        self.assertEqual(len(self.seed["edges"]) + 1, len(edges))


class GuardTests(unittest.TestCase):
    def test_station_coordinates_require_evidence(self) -> None:
        node = Node(NodeLabel.RIVER_STATION, {
            "station_id": "9999", "station_name": "Fixture",
            "latitude": 52.0, "longitude": -2.0})
        with self.assertRaises(GraphGuardError):
            validate_node(node)

    def test_margin_requires_typical_range_and_datum(self) -> None:
        node = Node(NodeLabel.OBSERVED_CONDITION, {
            "condition_id": "c1", "station_id": "2001", "observed_at": T0,
            "evidence_ref": "fixture", "margin_above_typical_high_m": 0.5})
        with self.assertRaises(GraphGuardError):
            validate_node(node)

    def test_report_relevance_requires_method(self) -> None:
        node = Node(NodeLabel.FLOOD_REPORT, {
            "report_id": "r1", "title": "Fixture", "source_org": "EA",
            "evidence_ref": "doc:r1:1", "severn_relevance": "relevant"})
        with self.assertRaises(GraphGuardError):
            validate_node(node)

    def test_derived_edge_requires_method(self) -> None:
        station_a = Node(NodeLabel.RIVER_STATION,
                         {"station_id": "1", "station_name": "A"})
        station_b = Node(NodeLabel.RIVER_STATION,
                         {"station_id": "2", "station_name": "B"})
        edge = Edge(RelationshipType.UPSTREAM_OF, station_a, station_b,
                    Provenance("fixture", T0, "evidence"),
                    {"derived": True})
        from knowledge_graph import validate_edge
        with self.assertRaises(GraphGuardError):
            validate_edge(edge)

    def test_unsupported_endpoint_pair_rejected(self) -> None:
        river = Node(NodeLabel.RIVER, {"river_id": "r", "river_name": "Severn"})
        station = Node(NodeLabel.RIVER_STATION,
                       {"station_id": "1", "station_name": "A"})
        edge = Edge(RelationshipType.STATION_ON_RIVER, river, station,
                    Provenance("fixture", T0, "evidence"))
        from knowledge_graph import validate_edge
        with self.assertRaises(GraphGuardError):
            validate_edge(edge)


class CypherTests(unittest.TestCase):
    def test_constraints_cover_new_labels(self) -> None:
        joined = "\n".join(constraint_statements())
        for token in ("FloodArea", "WarningLevel", "flood_area_id",
                      "warning_level_id"):
            self.assertIn(token, joined)

    def test_query_builders_parameterize(self) -> None:
        sentinel = "SENTINEL-XYZ"
        query, params = station_context(sentinel)
        self.assertNotIn(sentinel, query)
        self.assertEqual(sentinel, params["station_id"])
        query, params = stations_above_typical_range(0.5, T0)
        self.assertIn("$min_margin_m", query)
        self.assertEqual(0.5, params["min_margin_m"])

    def test_cypher_files_in_sync_and_clean(self) -> None:
        cypher_dir = ROOT / "knowledge_graph" / "cypher"
        files = {p.name: p.read_text(encoding="utf-8")
                 for p in sorted(cypher_dir.glob("*.cypher"))}
        self.assertEqual(
            ["001_constraints_indexes.cypher", "002_merge_templates.cypher",
             "003_queries.cypher"], sorted(files))
        joined = "\n".join(files.values())
        for token in ("CREATE CONSTRAINT", "MERGE", "$station_id",
                      "ASSOCIATED_FLOOD_AREA", "UPSTREAM_OF",
                      "margin_above_typical_high_m"):
            self.assertIn(token, joined, token)


if __name__ == "__main__":
    unittest.main()
