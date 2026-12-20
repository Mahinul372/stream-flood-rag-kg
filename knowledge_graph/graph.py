"""In-memory River Severn graph with the same guards/semantics as Cypher.

Used for unit tests, seed validation, and graph retrieval while Neo4j is
unavailable. It is not a substitute for Neo4j integration testing.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Any

from .guards import GraphGuardError, validate_edge, validate_node
from .schema import Edge, Node, NodeLabel, RelationshipType

Key = tuple[NodeLabel, str]


class InMemoryGraph:
    def __init__(self) -> None:
        self._nodes: dict[Key, Node] = {}
        self._edges: list[Edge] = []

    def add_node(self, node: Node) -> Node:
        validate_node(node)
        key = (node.label, node.node_id)
        existing = self._nodes.get(key)
        if existing is not None:
            existing.properties.update(node.properties)
            return existing
        self._nodes[key] = node
        return node

    def add_edge(self, edge: Edge) -> Edge:
        validate_edge(edge)
        edge.start = self.add_node(edge.start)
        edge.end = self.add_node(edge.end)
        self._edges.append(edge)
        return edge

    def get(self, label: NodeLabel, node_id: str) -> Node | None:
        return self._nodes.get((label, node_id))

    @property
    def nodes(self) -> list[Node]:
        return list(self._nodes.values())

    @property
    def edges(self) -> list[Edge]:
        return list(self._edges)

    def neighbours(
        self, node: Node, rel_type: RelationshipType | None = None,
        direction: str = "out",
    ) -> list[tuple[Edge, Node]]:
        if direction not in ("out", "in", "both"):
            raise GraphGuardError(f"unknown direction: {direction!r}")
        result: list[tuple[Edge, Node]] = []
        for edge in self._edges:
            if rel_type is not None and edge.rel_type is not rel_type:
                continue
            if direction in ("out", "both") and edge.start is node:
                result.append((edge, edge.end))
            elif direction in ("in", "both") and edge.end is node:
                result.append((edge, edge.start))
        return result

    def traverse(self, start: Node, max_depth: int = 2) -> list[Node]:
        """Breadth-first multi-hop traversal (undirected), start excluded."""
        if max_depth < 1:
            raise GraphGuardError("max_depth must be >= 1")
        seen: set[int] = {id(start)}
        order: list[Node] = []
        queue: deque[tuple[Node, int]] = deque([(start, 0)])
        while queue:
            node, depth = queue.popleft()
            if depth == max_depth:
                continue
            for _edge, nxt in self.neighbours(node, direction="both"):
                if id(nxt) not in seen:
                    seen.add(id(nxt))
                    order.append(nxt)
                    queue.append((nxt, depth + 1))
        return order

    def find_path(self, start: Node, goal: Node, max_depth: int = 4) -> list[Node]:
        if start is goal:
            return [start]
        seen: set[int] = {id(start)}
        queue: deque[tuple[Node, list[Node]]] = deque([(start, [start])])
        while queue:
            node, path = queue.popleft()
            if len(path) - 1 == max_depth:
                continue
            for _edge, nxt in self.neighbours(node, direction="both"):
                if nxt is goal:
                    return [*path, nxt]
                if id(nxt) not in seen:
                    seen.add(id(nxt))
                    queue.append((nxt, [*path, nxt]))
        return []

    # -- Query mirrors of cypher.py (synthetic conditions excluded) ----------
    def stations_above_typical_range(
        self, min_margin_m: float, as_of: datetime
    ) -> list[dict[str, Any]]:
        latest: dict[str, Node] = {}
        for edge in self._edges:
            if edge.rel_type is not RelationshipType.OBSERVED_AT:
                continue
            cond, station = edge.start, edge.end
            if cond.properties.get("ingestion_mode") == "synthetic_test":
                continue
            if cond.properties["observed_at"] > as_of:
                continue
            if cond.properties.get("margin_above_typical_high_m") is None:
                continue
            current = latest.get(station.node_id)
            if (current is None or cond.properties["observed_at"]
                    > current.properties["observed_at"]):
                latest[station.node_id] = cond
        rows = [
            {"station_id": sid,
             "observed_at": c.properties["observed_at"],
             "margin_above_typical_high_m": c.properties["margin_above_typical_high_m"],
             "evidence_ref": c.properties["evidence_ref"]}
            for sid, c in latest.items()
            if c.properties["margin_above_typical_high_m"] >= min_margin_m
        ]
        return sorted(rows, key=lambda r: -r["margin_above_typical_high_m"])

    def nearby_historical_conditions(
        self, station_id: str, radius_km: float,
        start: datetime, end: datetime,
    ) -> list[dict[str, Any]]:
        station = self.get(NodeLabel.RIVER_STATION, station_id)
        if station is None:
            return []
        rows: list[dict[str, Any]] = []
        for edge, other in self.neighbours(
                station, RelationshipType.NEARBY_STATION, direction="both"):
            if edge.properties["distance_km"] > radius_km:
                continue
            for cond_edge, _ in self.neighbours(
                    other, RelationshipType.OBSERVED_AT, direction="in"):
                cond = cond_edge.start
                if cond.properties.get("ingestion_mode") == "synthetic_test":
                    continue
                if start <= cond.properties["observed_at"] <= end:
                    rows.append({
                        "station_id": other.node_id,
                        "distance_km": edge.properties["distance_km"],
                        "distance_method": edge.properties["distance_method"],
                        "observed_at": cond.properties["observed_at"],
                        "margin_above_typical_high_m": cond.properties.get("margin_above_typical_high_m"),
                        "evidence_ref": cond.properties["evidence_ref"],
                    })
        return sorted(rows, key=lambda r: (r["observed_at"], r["distance_km"]))


    def downstream_stations(self, station_id: str) -> list[str]:
        """Station ids downstream via derived UPSTREAM_OF edges, in order."""
        station = self.get(NodeLabel.RIVER_STATION, station_id)
        if station is None:
            return []
        order: list[str] = []
        current = station
        seen = {station_id}
        while True:
            nxt = [node for _e, node in self.neighbours(
                current, RelationshipType.UPSTREAM_OF, direction="out")]
            if not nxt or nxt[0].node_id in seen:
                return order
            order.append(nxt[0].node_id)
            seen.add(nxt[0].node_id)
            current = nxt[0]

    def flood_areas_for_station(self, station_id: str) -> list[dict[str, Any]]:
        station = self.get(NodeLabel.RIVER_STATION, station_id)
        if station is None:
            return []
        rows = []
        for edge, area in self.neighbours(
                station, RelationshipType.ASSOCIATED_FLOOD_AREA, direction="out"):
            rows.append({
                "flood_area_id": area.node_id,
                "flood_area_name": area.properties["flood_area_name"],
                "method": edge.properties.get("method"),
                "evidence_ref": edge.provenance.evidence_ref if edge.provenance else None,
            })
        return sorted(rows, key=lambda r: r["flood_area_id"])

    def reports_for_affected_areas(
        self, location_name: str, start: datetime, end: datetime
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for loc in self.nodes:
            if (loc.label is not NodeLabel.LOCATION
                    or loc.properties["location_name"] != location_name):
                continue
            for _e, event in self.neighbours(
                    loc, RelationshipType.LOCATED_IN, direction="in"):
                if event.label is not NodeLabel.FLOOD_EVENT:
                    continue
                if not start <= event.properties["started_at"] <= end:
                    continue
                for _e2, report in self.neighbours(
                        event, RelationshipType.DOCUMENTS_EVENT, direction="in"):
                    rows.append({
                        "report_id": report.node_id,
                        "title": report.properties["title"],
                        "source_org": report.properties["source_org"],
                        "event_id": event.node_id,
                        "event_started_at": event.properties["started_at"],
                        "evidence_ref": report.properties["evidence_ref"],
                    })
        return sorted(rows, key=lambda r: r["event_started_at"], reverse=True)
