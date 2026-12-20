"""Guards: reject unsupported, unprovenanced, or invented graph facts."""

from __future__ import annotations

from datetime import datetime

from .schema import (
    ADMIN_LEVELS,
    DATUMS,
    INGESTION_MODES,
    NODE_REQUIRED_PROPERTIES,
    RELATIONSHIP_ENDPOINTS,
    Edge,
    Node,
    NodeLabel,
    Provenance,
    RelationshipType,
)


class GraphGuardError(ValueError):
    """Raised when a node/edge would assert something the evidence cannot support."""


def _require_tz_aware(value: object, field_name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise GraphGuardError(
            f"{field_name} must be a timezone-aware datetime; "
            "source timezone conventions must not be assumed")


def validate_provenance(provenance: Provenance | None) -> None:
    if provenance is None:
        raise GraphGuardError("every edge requires provenance")
    if not provenance.source_id or not provenance.evidence_ref:
        raise GraphGuardError("provenance requires source_id and evidence_ref")
    _require_tz_aware(provenance.source_timestamp, "provenance.source_timestamp")
    if provenance.ingestion_mode not in INGESTION_MODES:
        raise GraphGuardError(f"unknown ingestion_mode: {provenance.ingestion_mode!r}")


def validate_node(node: Node) -> None:
    if not isinstance(node.label, NodeLabel):
        raise GraphGuardError(f"unsupported node label: {node.label!r}")
    missing = NODE_REQUIRED_PROPERTIES[node.label] - node.properties.keys()
    if missing:
        raise GraphGuardError(f"{node.label.value} missing required properties: {sorted(missing)}")
    for key in NODE_REQUIRED_PROPERTIES[node.label]:
        if node.properties[key] in (None, ""):
            raise GraphGuardError(f"{node.label.value}.{key} must not be empty")
    props = node.properties
    if node.label is NodeLabel.RIVER_STATION:
        lat, lon = props.get("latitude"), props.get("longitude")
        if (lat is None) != (lon is None):
            raise GraphGuardError("station coordinates must be a pair or absent")
        if lat is not None:
            if not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lon) <= 180.0):
                raise GraphGuardError("station coordinates out of range")
            if not props.get("coordinate_evidence"):
                raise GraphGuardError(
                    "station coordinates require coordinate_evidence "
                    "(e.g. the EA flood-monitoring API station resource)")
        low, high = props.get("typical_range_low_m"), props.get("typical_range_high_m")
        if (low is None) != (high is None):
            raise GraphGuardError("typical range must be a low/high pair or absent")
        if low is not None and float(high) < float(low):
            raise GraphGuardError("typical_range_high_m precedes typical_range_low_m")
    if node.label is NodeLabel.LOCATION and props["admin_level"] not in ADMIN_LEVELS:
        raise GraphGuardError(f"unknown admin_level: {props['admin_level']!r}")
    if node.label is NodeLabel.FLOOD_EVENT:
        _require_tz_aware(props["started_at"], "FloodEvent.started_at")
        ended = props.get("ended_at")
        if ended is not None:
            _require_tz_aware(ended, "FloodEvent.ended_at")
            if ended < props["started_at"]:
                raise GraphGuardError("FloodEvent.ended_at precedes started_at")
    if node.label is NodeLabel.OBSERVED_CONDITION:
        _require_tz_aware(props["observed_at"], "ObservedCondition.observed_at")
        datum = props.get("datum", "unknown")
        if datum not in DATUMS:
            raise GraphGuardError(f"unknown datum: {datum!r}")
        # A margin above the EA typical range needs the level, the
        # station's typical-range high, and a known datum/unit.
        if props.get("margin_above_typical_high_m") is not None:
            if (props.get("water_level_m") is None
                    or props.get("typical_range_high_m") is None
                    or datum == "unknown"):
                raise GraphGuardError(
                    "margin_above_typical_high_m requires water_level_m, "
                    "typical_range_high_m and a known datum")
    if node.label is NodeLabel.FLOOD_REPORT:
        # Severn relevance is derived from the document's own text/metadata,
        # never assumed from the corpus it was harvested into.
        if props.get("severn_relevance") == "relevant" and not (
                props.get("relevance_method") and props.get("relevance_evidence")):
            raise GraphGuardError(
                "relevant FloodReport requires relevance_method and relevance_evidence")
        rights = props.get("rights")
        if rights is not None and not isinstance(rights, str):
            raise GraphGuardError("FloodReport.rights must be a string licence/rights note")


def validate_edge(edge: Edge) -> None:
    if not isinstance(edge.rel_type, RelationshipType):
        raise GraphGuardError(f"unsupported relationship type: {edge.rel_type!r}")
    validate_node(edge.start)
    validate_node(edge.end)
    validate_provenance(edge.provenance)
    if (edge.start.label, edge.end.label) not in RELATIONSHIP_ENDPOINTS[edge.rel_type]:
        raise GraphGuardError(
            f"unsupported edge {edge.start.label.value}-[{edge.rel_type.value}]->"
            f"{edge.end.label.value}")
    start_id = (edge.start.label, edge.start.node_id)
    end_id = (edge.end.label, edge.end.node_id)
    if start_id == end_id:
        raise GraphGuardError("self-edges are not permitted")
    if edge.properties.get("derived") is True and not (
            edge.properties.get("method") or edge.properties.get("distance_method")):
        raise GraphGuardError("derived edges require a method property")
    if edge.rel_type is RelationshipType.NEARBY_STATION:
        _validate_nearby(edge)
    if edge.rel_type is RelationshipType.UPSTREAM_OF:
        if not edge.properties.get("method"):
            raise GraphGuardError(
                "UPSTREAM_OF requires a method (it is a derived river-order claim)")
    if edge.rel_type is RelationshipType.ASSOCIATED_FLOOD_AREA:
        if not edge.properties.get("method"):
            raise GraphGuardError(
                "ASSOCIATED_FLOOD_AREA requires a method (name/town matching is derived)")
    if edge.rel_type is RelationshipType.OBSERVED_AT:
        if edge.start.properties["station_id"] != edge.end.node_id:
            raise GraphGuardError(
                "ObservedCondition.station_id must match its OBSERVED_AT station")
    if edge.rel_type is RelationshipType.DOCUMENTS_EVENT:
        if not edge.end.properties.get("evidence_ref"):
            raise GraphGuardError("DOCUMENTS_EVENT target event requires evidence_ref")


def _validate_nearby(edge: Edge) -> None:
    props = edge.properties
    distance = props.get("distance_km")
    if distance is None or float(distance) <= 0:
        raise GraphGuardError("NEARBY_STATION requires a positive distance_km")
    if not props.get("distance_method"):
        raise GraphGuardError("NEARBY_STATION requires distance_method")
    if props.get("coordinates_verified") is not True:
        raise GraphGuardError(
            "NEARBY_STATION requires coordinates_verified=true from a "
            "provenanced coordinate source")
    for node in (edge.start, edge.end):
        if node.properties.get("latitude") is None:
            raise GraphGuardError(
                "NEARBY_STATION requires provenanced coordinates on both stations")
