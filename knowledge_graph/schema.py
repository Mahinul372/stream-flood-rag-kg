"""Neo4j knowledge-graph schema: node labels, relationship types, provenance.

Grounded in DATA_AUDIT.md: station coordinates are unverified for the Jamuna
set, danger levels are not timeless, Jamuna relevance of reports is derived
(not an official tag), and no historical flood-event series exists yet.
Every relationship therefore carries provenance, and NEARBY_STATION edges
additionally require a distance, a method, and verified coordinates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class NodeLabel(str, Enum):
    RIVER_STATION = "RiverStation"
    RIVER = "River"
    LOCATION = "Location"
    FLOOD_EVENT = "FloodEvent"
    FLOOD_REPORT = "FloodReport"
    OBSERVED_CONDITION = "ObservedCondition"


class RelationshipType(str, Enum):
    STATION_ON_RIVER = "STATION_ON_RIVER"
    LOCATED_IN = "LOCATED_IN"
    OBSERVED_AT = "OBSERVED_AT"
    EXPERIENCED_FLOOD = "EXPERIENCED_FLOOD"
    DOCUMENTS_EVENT = "DOCUMENTS_EVENT"
    NEARBY_STATION = "NEARBY_STATION"


# The only permitted (start label, end label) pairs per relationship type.
RELATIONSHIP_ENDPOINTS: dict[RelationshipType, frozenset[tuple[NodeLabel, NodeLabel]]] = {
    RelationshipType.STATION_ON_RIVER: frozenset(
        {(NodeLabel.RIVER_STATION, NodeLabel.RIVER)}),
    RelationshipType.LOCATED_IN: frozenset({
        (NodeLabel.RIVER_STATION, NodeLabel.LOCATION),
        (NodeLabel.FLOOD_EVENT, NodeLabel.LOCATION),
        (NodeLabel.FLOOD_REPORT, NodeLabel.LOCATION),
    }),
    RelationshipType.OBSERVED_AT: frozenset(
        {(NodeLabel.OBSERVED_CONDITION, NodeLabel.RIVER_STATION)}),
    RelationshipType.EXPERIENCED_FLOOD: frozenset({
        (NodeLabel.RIVER_STATION, NodeLabel.FLOOD_EVENT),
        (NodeLabel.LOCATION, NodeLabel.FLOOD_EVENT),
    }),
    RelationshipType.DOCUMENTS_EVENT: frozenset(
        {(NodeLabel.FLOOD_REPORT, NodeLabel.FLOOD_EVENT)}),
    RelationshipType.NEARBY_STATION: frozenset(
        {(NodeLabel.RIVER_STATION, NodeLabel.RIVER_STATION)}),
}

# Identity property per label (unique constraint target in Neo4j).
NODE_ID_PROPERTY: dict[NodeLabel, str] = {
    NodeLabel.RIVER_STATION: "station_id",
    NodeLabel.RIVER: "river_id",
    NodeLabel.LOCATION: "location_id",
    NodeLabel.FLOOD_EVENT: "event_id",
    NodeLabel.FLOOD_REPORT: "report_id",
    NodeLabel.OBSERVED_CONDITION: "condition_id",
}

# Required properties per label. Coordinates are NOT required on stations:
# they are unverified and must stay absent until reconciled with provenance.
NODE_REQUIRED_PROPERTIES: dict[NodeLabel, frozenset[str]] = {
    NodeLabel.RIVER_STATION: frozenset({"station_id", "station_name"}),
    NodeLabel.RIVER: frozenset({"river_id", "river_name"}),
    NodeLabel.LOCATION: frozenset({"location_id", "location_name", "admin_level"}),
    NodeLabel.FLOOD_EVENT: frozenset({"event_id", "started_at", "evidence_ref"}),
    NodeLabel.FLOOD_REPORT: frozenset(
        {"report_id", "title", "source_org", "evidence_ref"}),
    NodeLabel.OBSERVED_CONDITION: frozenset(
        {"condition_id", "station_id", "observed_at", "evidence_ref"}),
}

INGESTION_MODES = frozenset(
    {"live", "delayed", "historical_replay", "historical_backfill", "synthetic_test", "unknown"})
DATUMS = frozenset({"mMSL", "mPWD", "unknown"})
ADMIN_LEVELS = frozenset({"division", "district", "upazila", "union", "basin", "other"})


@dataclass(frozen=True)
class Provenance:
    """Evidence attached to every edge (and available on nodes).

    ``source_timestamp`` is when the source observed/published the fact --
    not when this system ingested it. ``evidence_ref`` points at the exact
    record/document (bronze record id, report id, bulletin, ...).
    """

    source_id: str
    source_timestamp: datetime
    evidence_ref: str
    ingestion_mode: str = "unknown"

    def as_properties(self) -> dict[str, Any]:
        return {
            "provenance_source_id": self.source_id,
            "provenance_source_timestamp": self.source_timestamp.astimezone(timezone.utc).isoformat(),
            "provenance_evidence_ref": self.evidence_ref,
            "provenance_ingestion_mode": self.ingestion_mode,
        }


@dataclass
class Node:
    label: NodeLabel
    properties: dict[str, Any] = field(default_factory=dict)

    @property
    def node_id(self) -> str:
        return str(self.properties[NODE_ID_PROPERTY[self.label]])


@dataclass
class Edge:
    rel_type: RelationshipType
    start: Node
    end: Node
    provenance: Provenance | None
    properties: dict[str, Any] = field(default_factory=dict)
