"""Neo4j knowledge-graph schema for the River Severn (England).

Nodes and edges are seeded only from source-supported facts: Environment
Agency (EA) flood-monitoring API station / flood-area records, EA dataset
metadata, and verified EA / Met Office / Flood Forecasting Centre reports
(see ``corpus/manifest.json``).  Every relationship carries provenance;
derived relationships (straight-line proximity, downstream order,
name-matched station/flood-area association) must say so in their
properties and name their method.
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
    FLOOD_AREA = "FloodArea"
    FLOOD_EVENT = "FloodEvent"
    FLOOD_REPORT = "FloodReport"
    WARNING_LEVEL = "WarningLevel"
    OBSERVED_CONDITION = "ObservedCondition"


class RelationshipType(str, Enum):
    STATION_ON_RIVER = "STATION_ON_RIVER"
    AREA_ON_RIVER = "AREA_ON_RIVER"
    LOCATED_IN = "LOCATED_IN"
    ASSOCIATED_FLOOD_AREA = "ASSOCIATED_FLOOD_AREA"
    UPSTREAM_OF = "UPSTREAM_OF"
    NEARBY_STATION = "NEARBY_STATION"
    OBSERVED_AT = "OBSERVED_AT"
    EXPERIENCED_FLOOD = "EXPERIENCED_FLOOD"
    DOCUMENTS_EVENT = "DOCUMENTS_EVENT"
    MENTIONS_STATION = "MENTIONS_STATION"
    MENTIONS_LOCATION = "MENTIONS_LOCATION"
    DEFINED_IN = "DEFINED_IN"


# The only permitted (start label, end label) pairs per relationship type.
RELATIONSHIP_ENDPOINTS: dict[RelationshipType, frozenset[tuple[NodeLabel, NodeLabel]]] = {
    RelationshipType.STATION_ON_RIVER: frozenset(
        {(NodeLabel.RIVER_STATION, NodeLabel.RIVER)}),
    RelationshipType.AREA_ON_RIVER: frozenset(
        {(NodeLabel.FLOOD_AREA, NodeLabel.RIVER)}),
    RelationshipType.LOCATED_IN: frozenset({
        (NodeLabel.RIVER_STATION, NodeLabel.LOCATION),
        (NodeLabel.FLOOD_AREA, NodeLabel.LOCATION),
        (NodeLabel.FLOOD_EVENT, NodeLabel.LOCATION),
        (NodeLabel.FLOOD_REPORT, NodeLabel.LOCATION),
    }),
    RelationshipType.ASSOCIATED_FLOOD_AREA: frozenset(
        {(NodeLabel.RIVER_STATION, NodeLabel.FLOOD_AREA)}),
    RelationshipType.UPSTREAM_OF: frozenset(
        {(NodeLabel.RIVER_STATION, NodeLabel.RIVER_STATION)}),
    RelationshipType.NEARBY_STATION: frozenset(
        {(NodeLabel.RIVER_STATION, NodeLabel.RIVER_STATION)}),
    RelationshipType.OBSERVED_AT: frozenset(
        {(NodeLabel.OBSERVED_CONDITION, NodeLabel.RIVER_STATION)}),
    RelationshipType.EXPERIENCED_FLOOD: frozenset({
        (NodeLabel.RIVER_STATION, NodeLabel.FLOOD_EVENT),
        (NodeLabel.LOCATION, NodeLabel.FLOOD_EVENT),
    }),
    RelationshipType.DOCUMENTS_EVENT: frozenset(
        {(NodeLabel.FLOOD_REPORT, NodeLabel.FLOOD_EVENT)}),
    RelationshipType.MENTIONS_STATION: frozenset(
        {(NodeLabel.FLOOD_REPORT, NodeLabel.RIVER_STATION)}),
    RelationshipType.MENTIONS_LOCATION: frozenset(
        {(NodeLabel.FLOOD_REPORT, NodeLabel.LOCATION)}),
    RelationshipType.DEFINED_IN: frozenset(
        {(NodeLabel.WARNING_LEVEL, NodeLabel.FLOOD_REPORT)}),
}

# Identity property per label (unique constraint target in Neo4j).
NODE_ID_PROPERTY: dict[NodeLabel, str] = {
    NodeLabel.RIVER_STATION: "station_id",
    NodeLabel.RIVER: "river_id",
    NodeLabel.LOCATION: "location_id",
    NodeLabel.FLOOD_AREA: "flood_area_id",
    NodeLabel.FLOOD_EVENT: "event_id",
    NodeLabel.FLOOD_REPORT: "report_id",
    NodeLabel.WARNING_LEVEL: "warning_level_id",
    NodeLabel.OBSERVED_CONDITION: "condition_id",
}

NODE_REQUIRED_PROPERTIES: dict[NodeLabel, frozenset[str]] = {
    NodeLabel.RIVER_STATION: frozenset({"station_id", "station_name"}),
    NodeLabel.RIVER: frozenset({"river_id", "river_name"}),
    NodeLabel.LOCATION: frozenset({"location_id", "location_name", "admin_level"}),
    NodeLabel.FLOOD_AREA: frozenset({"flood_area_id", "flood_area_name"}),
    NodeLabel.FLOOD_EVENT: frozenset({"event_id", "started_at", "evidence_ref"}),
    NodeLabel.FLOOD_REPORT: frozenset(
        {"report_id", "title", "source_org", "evidence_ref"}),
    NodeLabel.WARNING_LEVEL: frozenset({"warning_level_id", "warning_level_name"}),
    NodeLabel.OBSERVED_CONDITION: frozenset(
        {"condition_id", "station_id", "observed_at", "evidence_ref"}),
}

INGESTION_MODES = frozenset(
    {"live", "delayed", "historical_replay", "historical_backfill",
     "metadata_snapshot", "synthetic_test", "unknown"})
# EA stage measures are reported in metres above station datum (mASD);
# some EA measures use mAOD.  A margin claim must name its datum/unit.
DATUMS = frozenset({"mASD", "mAOD", "m", "unknown"})
ADMIN_LEVELS = frozenset(
    {"county", "catchment", "river_basin_district", "flood_risk_area",
     "town", "other"})


@dataclass(frozen=True)
class Provenance:
    """Evidence attached to every edge (and available on nodes).

    ``source_timestamp`` is when the source observed/published the fact --
    not when this system ingested it. ``evidence_ref`` points at the exact
    record/document (EA API resource URI, corpus document id, ...).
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
