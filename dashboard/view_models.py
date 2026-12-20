"""Pure view models for the Streamlit dashboard.

These builders turn plain mappings (as a future warehouse/API layer would
return) into display-ready dataclasses. They contain no Streamlit, SQL,
graph, or network code and they never invent values: a missing input
stays ``None`` / ``unknown`` / ``unavailable`` with an explicit reason.

The default dashboard state is honestly empty/blocked, reflecting the
Phase 1 audit gates (FFWC registration, NASA Earthdata authorization,
ReliefWeb approved ``appname``, Docker-capable integration environment).
No synthetic demo rows are provided anywhere in this package.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlparse

from .state import (
    FreshnessAssessment,
    FreshnessStatus,
    FreshnessThresholds,
    classify_freshness,
)

__all__ = [
    "AccessBlockerView",
    "CitationView",
    "DashboardState",
    "GraphEvidenceView",
    "PredictionAvailabilityView",
    "RagEvidenceView",
    "RainfallView",
    "RelationshipView",
    "StationDangerView",
    "build_dashboard_state",
    "build_graph_evidence_view",
    "build_prediction_view",
    "build_rag_evidence_view",
    "build_rainfall_view",
    "build_station_danger_view",
    "default_access_blockers",
    "empty_dashboard_state",
    "sort_station_danger_views",
]


def _as_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Station danger-level comparison
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class StationDangerView:
    station_id: Optional[str]
    station_name: Optional[str]
    water_level_m: Optional[float]
    danger_level_m: Optional[float]
    margin_m: Optional[float]  # danger - water; negative means above danger
    status: str  # "above_danger" | "at_danger" | "below_danger" | "unknown"
    datum: Optional[str]
    freshness: FreshnessAssessment
    warnings: Tuple[str, ...] = ()

    @property
    def status_label(self) -> str:
        return {
            "above_danger": "Above danger level",
            "at_danger": "At danger level",
            "below_danger": "Below danger level",
            "unknown": "Unknown — insufficient verified data",
        }[self.status]


def build_station_danger_view(
    record: Mapping[str, Any],
    *,
    now: Optional[datetime] = None,
    thresholds: Optional[FreshnessThresholds] = None,
) -> StationDangerView:
    """Build one station row from a mapping; missing values stay missing.

    Expected keys (all optional except identity): ``station_id``,
    ``station_name``, ``water_level_m``, ``danger_level_m``, ``datum``,
    ``water_level_datum``, ``danger_level_datum``, ``mode``,
    ``observed_at``, ``ingested_at``.

    A comparison is refused (``unknown``) when either level is missing or
    the two levels declare different datums — the audit found mPWD vs
    mMSL differences of roughly 0.45 m, so mixing datums would fabricate
    a margin.
    """
    water = _as_float(record.get("water_level_m"))
    danger = _as_float(record.get("danger_level_m"))
    water_datum = record.get("water_level_datum") or record.get("datum")
    danger_datum = record.get("danger_level_datum") or record.get("datum")
    warnings = []

    margin: Optional[float] = None
    status = "unknown"
    if water is None:
        warnings.append("Water level missing (never treated as zero).")
    if danger is None:
        warnings.append("Danger level missing for this observation time.")
    if water is not None and danger is not None:
        if water_datum and danger_datum and str(water_datum) != str(danger_datum):
            warnings.append(
                f"Datum mismatch (water {water_datum!r} vs danger "
                f"{danger_datum!r}); comparison refused."
            )
        else:
            margin = danger - water
            if margin < 0:
                status = "above_danger"
            elif margin == 0:
                status = "at_danger"
            else:
                status = "below_danger"

    freshness = classify_freshness(
        record.get("mode"),
        record.get("observed_at"),
        record.get("ingested_at"),
        now=now,
        thresholds=thresholds,
    )
    return StationDangerView(
        station_id=record.get("station_id"),
        station_name=record.get("station_name"),
        water_level_m=water,
        danger_level_m=danger,
        margin_m=margin,
        status=status,
        datum=water_datum or danger_datum,
        freshness=freshness,
        warnings=tuple(warnings),
    )


def sort_station_danger_views(
    views: Sequence[StationDangerView],
) -> Tuple[StationDangerView, ...]:
    """Most urgent first: above danger (largest exceedance), then closest
    to danger, unknown last. Deterministic tie-break on station id."""
    rank = {"above_danger": 0, "at_danger": 1, "below_danger": 2, "unknown": 3}

    def key(view: StationDangerView):
        margin = view.margin_m if view.margin_m is not None else float("inf")
        return (rank[view.status], margin, view.station_id or "")

    return tuple(sorted(views, key=key))


# --------------------------------------------------------------------------
# Rainfall
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RainfallView:
    available: bool
    accumulation_mm: Optional[float]
    window_hours: Optional[float]
    product: Optional[str]  # e.g. IMERG run label supplied by producer
    freshness: FreshnessAssessment
    reason: str


def build_rainfall_view(
    record: Optional[Mapping[str, Any]] = None,
    *,
    now: Optional[datetime] = None,
    thresholds: Optional[FreshnessThresholds] = None,
) -> RainfallView:
    """Rainfall accumulation view; unavailable unless a real record exists."""
    if not record:
        return RainfallView(
            available=False,
            accumulation_mm=None,
            window_hours=None,
            product=None,
            freshness=classify_freshness(None, None, now=now, thresholds=thresholds),
            reason=(
                "No rainfall record available. NASA GPM IMERG numeric "
                "access requires Earthdata Login and GES DISC "
                "authorization (Phase 1 audit gate)."
            ),
        )
    accumulation = _as_float(record.get("accumulation_mm"))
    window = _as_float(record.get("window_hours"))
    freshness = classify_freshness(
        record.get("mode"),
        record.get("observed_at"),
        record.get("ingested_at"),
        now=now,
        thresholds=thresholds,
    )
    if accumulation is None or accumulation < 0:
        return RainfallView(
            False, None, window, record.get("product"), freshness,
            "Rainfall accumulation missing or invalid; not displayed as zero.",
        )
    if window is None or window <= 0:
        return RainfallView(
            False, accumulation, None, record.get("product"), freshness,
            "Accumulation window missing/invalid, so the value is not interpretable.",
        )
    return RainfallView(
        True, accumulation, window, record.get("product"), freshness,
        "Rainfall accumulation supplied by producer record.",
    )


# --------------------------------------------------------------------------
# Prediction availability
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PredictionAvailabilityView:
    available: bool
    horizon_hours: int
    probability: Optional[float]
    station_id: Optional[str]
    reason: str
    blockers: Tuple[str, ...] = ()


def build_prediction_view(
    record: Optional[Mapping[str, Any]] = None,
    *,
    gated: bool = True,
    horizon_hours: int = 24,
) -> PredictionAvailabilityView:
    """24-hour danger-level prediction availability.

    While ``gated`` is true (the Phase 1 position: no verified historical
    FFWC series/labels), any probability in the record is discarded and
    the prediction is reported unavailable. A probability is only shown
    for an ungated record with a value in [0, 1].
    """
    if gated:
        return PredictionAvailabilityView(
            available=False,
            horizon_hours=horizon_hours,
            probability=None,
            station_id=(record or {}).get("station_id"),
            reason=(
                "Prediction experiment is gated: no verified historical "
                "FFWC series, timezone, danger-level history, or label "
                "counts yet (Phase 1 audit). No probability is shown."
            ),
            blockers=(
                "FFWC historical access unverified",
                "Station coordinates unverified for 9 of 10 Jamuna stations",
                "Danger-level history/datum unverified",
            ),
        )
    if not record:
        return PredictionAvailabilityView(
            False, horizon_hours, None, None,
            "No prediction record available.", (),
        )
    probability = _as_float(record.get("probability"))
    if probability is None or not 0.0 <= probability <= 1.0:
        return PredictionAvailabilityView(
            False, horizon_hours, None, record.get("station_id"),
            "Prediction probability missing or outside [0, 1]; not displayed.", (),
        )
    return PredictionAvailabilityView(
        True, horizon_hours, probability, record.get("station_id"),
        "Prediction supplied by model record.", (),
    )


# --------------------------------------------------------------------------
# Graph / RAG evidence and citations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class CitationView:
    title: Optional[str]
    source_organisation: Optional[str]
    url: Optional[str]
    published_at: Optional[datetime]
    excerpt: Optional[str]
    relevance_label: Optional[str]  # derived label, never an official tag
    url_is_valid: bool


def _citation(record: Mapping[str, Any]) -> CitationView:
    url = record.get("url") or record.get("canonical_url")
    valid = False
    if url:
        parsed = urlparse(str(url))
        valid = parsed.scheme in ("http", "https") and bool(parsed.netloc)
    return CitationView(
        title=record.get("title"),
        source_organisation=record.get("source_organisation") or record.get("source"),
        url=str(url) if url else None,
        published_at=record.get("published_at"),
        excerpt=record.get("excerpt"),
        relevance_label=record.get("relevance_label"),
        url_is_valid=valid,
    )


@dataclass(frozen=True)
class RelationshipView:
    source: str
    relation: str
    target: str
    evidence_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphEvidenceView:
    available: bool
    relationships: Tuple[RelationshipView, ...]
    node_count: int
    reason: str


def build_graph_evidence_view(
    relationships: Optional[Iterable[Mapping[str, Any]]] = None,
) -> GraphEvidenceView:
    """Knowledge-graph evidence; empty until verified relationships exist."""
    rows = []
    nodes = set()
    for record in relationships or ():
        source, relation, target = (
            record.get("source"), record.get("relation"), record.get("target"),
        )
        if not source or not relation or not target:
            continue  # incomplete triple: skip rather than invent endpoints
        rows.append(
            RelationshipView(
                str(source), str(relation), str(target),
                tuple(str(e) for e in record.get("evidence_ids", ())),
            )
        )
        nodes.update((str(source), str(target)))
    if not rows:
        return GraphEvidenceView(
            False, (), 0,
            "No verified knowledge-graph relationships available yet. "
            "Station coordinates/relationships and the report corpus are "
            "still gated (Phase 1 audit).",
        )
    return GraphEvidenceView(
        True, tuple(rows), len(nodes),
        "Relationships supplied by graph record set.",
    )


@dataclass(frozen=True)
class RagEvidenceView:
    status: str  # "answered" | "insufficient_evidence" | "unavailable"
    answer: Optional[str]
    citations: Tuple[CitationView, ...]
    configuration: Optional[str]
    reason: str


def build_rag_evidence_view(
    record: Optional[Mapping[str, Any]] = None,
) -> RagEvidenceView:
    """Evidence-grounded answer view.

    An answer without at least one citation is suppressed and reported as
    ``insufficient_evidence`` — the dashboard must not present uncited
    generated text as flood intelligence.
    """
    if not record:
        return RagEvidenceView(
            "unavailable", None, (), None,
            "Hybrid Graph-RAG is not available yet: the ReliefWeb report "
            "corpus requires a pre-approved API appname, and structured/"
            "graph evidence is not ingested (Phase 1 audit gates).",
        )
    citations = tuple(_citation(c) for c in record.get("citations", ()))
    answer = record.get("answer")
    if not answer or not citations:
        return RagEvidenceView(
            "insufficient_evidence", None, citations,
            record.get("configuration"),
            "Insufficient evidence: no cited answer can be shown.",
        )
    return RagEvidenceView(
        "answered", str(answer), citations, record.get("configuration"),
        "Answer supplied with citations; verify each citation before use.",
    )


# --------------------------------------------------------------------------
# Access blockers and aggregate state
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class AccessBlockerView:
    source: str
    status: str  # "blocked" | "available" | "unknown"
    gate: str
    required_action: str


def default_access_blockers() -> Tuple[AccessBlockerView, ...]:
    """Access gates exactly as recorded in the Phase 1 audit.

    These are documented project facts, not live probe results; the
    dashboard labels them as audit-recorded gates.
    """
    return (
        AccessBlockerView(
            "FFWC/BWDB river observations", "blocked",
            "Developer documentation, endpoints, schema, history, "
            "coordinates, timezone, and licence are registration-gated.",
            "Register with FFWC/BWDB and obtain the documentation.",
        ),
        AccessBlockerView(
            "NASA GPM IMERG rainfall", "blocked",
            "Numeric granule download requires Earthdata Login and "
            "NASA GESDISC DATA ARCHIVE authorization.",
            "Create/authorise the Earthdata account, then validate a "
            "small Jamuna subset.",
        ),
        AccessBlockerView(
            "ReliefWeb flood reports", "blocked",
            "API access requires a pre-approved appname.",
            "Request an approved ReliefWeb appname.",
        ),
        AccessBlockerView(
            "Prediction experiment", "blocked",
            "No verified historical labels/class balance; gated by audit.",
            "Decide go/redesign from actual label counts after FFWC access.",
        ),
        AccessBlockerView(
            "Full-stack integration environment", "unknown",
            "Docker/Kafka/PostgreSQL/Neo4j were unavailable in the audit "
            "VM; Compose is statically validated only.",
            "Run Compose on a Docker-capable machine and record results.",
        ),
    )


@dataclass(frozen=True)
class DashboardState:
    freshness: FreshnessAssessment
    stations: Tuple[StationDangerView, ...]
    rainfall: RainfallView
    prediction: PredictionAvailabilityView
    graph: GraphEvidenceView
    rag: RagEvidenceView
    blockers: Tuple[AccessBlockerView, ...] = field(default_factory=default_access_blockers)

    @property
    def is_empty(self) -> bool:
        return not self.stations and not self.rainfall.available


def build_dashboard_state(
    station_records: Optional[Iterable[Mapping[str, Any]]] = None,
    *,
    rainfall_record: Optional[Mapping[str, Any]] = None,
    prediction_record: Optional[Mapping[str, Any]] = None,
    prediction_gated: bool = True,
    relationships: Optional[Iterable[Mapping[str, Any]]] = None,
    rag_record: Optional[Mapping[str, Any]] = None,
    blockers: Optional[Sequence[AccessBlockerView]] = None,
    now: Optional[datetime] = None,
    thresholds: Optional[FreshnessThresholds] = None,
) -> DashboardState:
    """Aggregate view state. Overall freshness is the *least* live claim
    among station feeds, so one replay feed can never be hidden behind a
    live banner."""
    stations = sort_station_danger_views(
        tuple(
            build_station_danger_view(r, now=now, thresholds=thresholds)
            for r in (station_records or ())
        )
    )
    if not stations:
        overall = classify_freshness(None, None, now=now, thresholds=thresholds)
    else:
        # Precedence: synthetic > replay > no_data > delayed > live.
        precedence = {
            FreshnessStatus.SYNTHETIC_TEST: 0,
            FreshnessStatus.HISTORICAL_REPLAY: 1,
            FreshnessStatus.NO_DATA: 2,
            FreshnessStatus.DELAYED: 3,
            FreshnessStatus.LIVE: 4,
        }
        overall = min(
            (s.freshness for s in stations),
            key=lambda f: precedence[f.status],
        )
    return DashboardState(
        freshness=overall,
        stations=stations,
        rainfall=build_rainfall_view(rainfall_record, now=now, thresholds=thresholds),
        prediction=build_prediction_view(prediction_record, gated=prediction_gated),
        graph=build_graph_evidence_view(relationships),
        rag=build_rag_evidence_view(rag_record),
        blockers=tuple(blockers) if blockers is not None else default_access_blockers(),
    )


def empty_dashboard_state(now: Optional[datetime] = None) -> DashboardState:
    """The honest default: no rows, prediction gated, blockers shown."""
    return build_dashboard_state(now=now)
