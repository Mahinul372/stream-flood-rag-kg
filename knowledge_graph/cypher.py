"""Parameterized Cypher builders.

User-supplied values are NEVER string-interpolated into a query: they travel
in the parameter dict. The only interpolated tokens are node labels,
relationship types and identity property names drawn from the schema
whitelists in schema.py (Cypher cannot parameterize those).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .guards import GraphGuardError, validate_edge, validate_node
from .schema import (
    NODE_ID_PROPERTY,
    RELATIONSHIP_ENDPOINTS,
    Edge,
    Node,
    NodeLabel,
    RelationshipType,
)

Query = tuple[str, dict[str, Any]]


def constraint_statements() -> list[str]:
    """Uniqueness constraints + lookup indexes (static, no parameters)."""
    statements = []
    for label, id_prop in NODE_ID_PROPERTY.items():
        statements.append(
            f"CREATE CONSTRAINT {label.value.lower()}_{id_prop}_unique IF NOT EXISTS "
            f"FOR (n:{label.value}) REQUIRE n.{id_prop} IS UNIQUE")
    statements += [
        "CREATE INDEX observed_condition_observed_at IF NOT EXISTS "
        "FOR (n:ObservedCondition) ON (n.observed_at)",
        "CREATE INDEX flood_event_started_at IF NOT EXISTS "
        "FOR (n:FloodEvent) ON (n.started_at)",
        "CREATE INDEX flood_report_published_at IF NOT EXISTS "
        "FOR (n:FloodReport) ON (n.published_at)",
        "CREATE INDEX location_name IF NOT EXISTS "
        "FOR (n:Location) ON (n.location_name)",
        "CREATE INDEX river_station_name IF NOT EXISTS "
        "FOR (n:RiverStation) ON (n.station_name)",
    ]
    return statements


def _serialisable(value: Any) -> Any:
    """Store datetimes as canonical UTC ISO strings for Cypher comparison.

    Neo4j string comparison is only chronological when every timestamp uses
    the same offset/format, so timezone-aware values are normalised to UTC.
    Naive datetimes are rejected by the graph guards where they are required.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise GraphGuardError("datetime properties must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat()
    return value


def merge_node(node: Node) -> Query:
    validate_node(node)
    id_prop = NODE_ID_PROPERTY[node.label]
    props = {k: _serialisable(v) for k, v in node.properties.items()}
    query = (
        f"MERGE (n:{node.label.value} {{{id_prop}: $node_id}}) "
        "SET n += $properties "
        "RETURN n"
    )
    return query, {"node_id": props[id_prop], "properties": props}


def merge_relationship(edge: Edge) -> Query:
    validate_edge(edge)
    assert edge.provenance is not None  # enforced by validate_edge
    start_id_prop = NODE_ID_PROPERTY[edge.start.label]
    end_id_prop = NODE_ID_PROPERTY[edge.end.label]
    props = {k: _serialisable(v) for k, v in edge.properties.items()}
    props.update(edge.provenance.as_properties())
    query = (
        f"MATCH (a:{edge.start.label.value} {{{start_id_prop}: $start_id}}) "
        f"MATCH (b:{edge.end.label.value} {{{end_id_prop}: $end_id}}) "
        f"MERGE (a)-[r:{edge.rel_type.value}]->(b) "
        "SET r += $properties "
        "RETURN r"
    )
    return query, {
        "start_id": edge.start.node_id,
        "end_id": edge.end.node_id,
        "properties": props,
    }


def _require_limit(limit: int) -> None:
    if not isinstance(limit, int) or not 1 <= limit <= 500:
        raise GraphGuardError("limit must be an integer in [1, 500]")


def stations_approaching_danger(
    max_margin_m: float, as_of: datetime, limit: int = 50
) -> Query:
    """Stations whose latest condition at/before as_of is within a margin.

    Synthetic unit-test conditions are excluded. Margin exists only where
    level + contemporaneous same-datum danger level support it (guards).
    """
    _require_limit(limit)
    if max_margin_m < 0:
        raise GraphGuardError("max_margin_m must be non-negative")
    query = """
MATCH (c:ObservedCondition)-[:OBSERVED_AT]->(s:RiverStation)
WHERE c.observed_at <= $as_of
  AND c.margin_to_danger_m IS NOT NULL
  AND c.margin_to_danger_m <= $max_margin_m
  AND coalesce(c.ingestion_mode, 'unknown') <> 'synthetic_test'
WITH s, c ORDER BY c.observed_at DESC
WITH s, head(collect(c)) AS latest
RETURN s.station_id AS station_id, s.station_name AS station_name,
       latest.observed_at AS observed_at,
       latest.water_level_m AS water_level_m,
       latest.danger_level_m AS danger_level_m,
       latest.margin_to_danger_m AS margin_to_danger_m,
       latest.evidence_ref AS evidence_ref
ORDER BY margin_to_danger_m ASC
LIMIT $limit
""".strip()
    return query, {"as_of": _serialisable(as_of),
                   "max_margin_m": float(max_margin_m), "limit": limit}


def nearby_historical_conditions(
    station_id: str, radius_km: float, start: datetime, end: datetime,
    limit: int = 100,
) -> Query:
    """Historical conditions at verified-nearby stations in a time window.

    Traverses NEARBY_STATION (which guards only allow with verified
    coordinates + distance method), so it returns nothing until coordinates
    are reconciled -- by design, not by omission.
    """
    _require_limit(limit)
    if radius_km <= 0 or end < start:
        raise GraphGuardError("radius_km must be positive and end >= start")
    query = """
MATCH (s:RiverStation {station_id: $station_id})
      -[near:NEARBY_STATION]-(other:RiverStation)
WHERE near.distance_km <= $radius_km
  AND near.coordinates_verified = true
MATCH (c:ObservedCondition)-[:OBSERVED_AT]->(other)
WHERE c.observed_at >= $start AND c.observed_at <= $end
  AND coalesce(c.ingestion_mode, 'unknown') <> 'synthetic_test'
RETURN other.station_id AS station_id, near.distance_km AS distance_km,
       near.distance_method AS distance_method,
       c.observed_at AS observed_at, c.water_level_m AS water_level_m,
       c.margin_to_danger_m AS margin_to_danger_m,
       c.evidence_ref AS evidence_ref
ORDER BY c.observed_at ASC, distance_km ASC
LIMIT $limit
""".strip()
    return query, {"station_id": station_id, "radius_km": float(radius_km),
                   "start": _serialisable(start), "end": _serialisable(end),
                   "limit": limit}


def reports_for_affected_areas(
    location_name: str, start: datetime, end: datetime, limit: int = 50
) -> Query:
    """Reports documenting flood events that affected a named location."""
    _require_limit(limit)
    if end < start:
        raise GraphGuardError("end must be >= start")
    query = """
MATCH (loc:Location {location_name: $location_name})
      <-[:LOCATED_IN]-(event:FloodEvent)
      <-[:DOCUMENTS_EVENT]-(report:FloodReport)
WHERE event.started_at >= $start AND event.started_at <= $end
RETURN report.report_id AS report_id, report.title AS title,
       report.source_org AS source_org,
       report.published_at AS published_at,
       event.event_id AS event_id, event.started_at AS event_started_at,
       report.evidence_ref AS evidence_ref
ORDER BY event_started_at DESC
LIMIT $limit
""".strip()
    return query, {"location_name": location_name, "start": start.isoformat(),
                   "end": end.isoformat(), "limit": limit}


def station_context(station_id: str, limit: int = 100) -> Query:
    """Multi-hop context: river, location, nearby stations, flood events."""
    _require_limit(limit)
    query = """
MATCH (s:RiverStation {station_id: $station_id})
OPTIONAL MATCH (s)-[:STATION_ON_RIVER]->(river:River)
OPTIONAL MATCH (s)-[:LOCATED_IN]->(loc:Location)
OPTIONAL MATCH (s)-[near:NEARBY_STATION]-(other:RiverStation)
OPTIONAL MATCH (s)-[:EXPERIENCED_FLOOD]->(event:FloodEvent)
RETURN s.station_id AS station_id, s.station_name AS station_name,
       river.river_name AS river_name, loc.location_name AS location_name,
       collect(DISTINCT {station_id: other.station_id,
                         distance_km: near.distance_km}) AS nearby_stations,
       collect(DISTINCT event.event_id) AS flood_event_ids
LIMIT $limit
""".strip()
    return query, {"station_id": station_id, "limit": limit}


__all__ = [
    "Query", "constraint_statements", "merge_node", "merge_relationship",
    "stations_approaching_danger", "nearby_historical_conditions",
    "reports_for_affected_areas", "station_context",
    "NodeLabel", "RelationshipType", "RELATIONSHIP_ENDPOINTS",
]
