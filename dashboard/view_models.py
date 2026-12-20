"""Pure view models for the River Severn Streamlit dashboard.

These builders turn plain mappings (as a warehouse/API layer would
return) into display-ready dataclasses. They contain no Streamlit, SQL,
graph, or network code and they never invent values: a missing input
stays ``None`` / ``unknown`` / ``unavailable`` with an explicit reason.

Study scope (DATA_AUDIT.md): the non-tidal River Severn from Montford
to Haw Bridge, England. The tidal Gloucester-Sharpness reach is
excluded from prediction. Station status is expressed against the
bankfull flow threshold (m3/s), with QMED and Q05 thresholds shown
alongside. The default dashboard state is honestly empty: no station
rows are fabricated to fill the page, and prediction/RAG results are
shown only when real result records are supplied.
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
    "DEFAULT_STATION_NAME",
    "STUDY_REACH",
    "AccessBlockerView",
    "CitationView",
    "DashboardState",
    "GraphEvidenceView",
    "PredictionAvailabilityView",
    "RagEvidenceView",
    "RainfallView",
    "RelationshipView",
    "StationThresholdView",
    "build_dashboard_state",
    "build_graph_evidence_view",
    "build_prediction_view",
    "build_rag_evidence_view",
    "build_rainfall_view",
    "build_station_threshold_view",
    "default_access_blockers",
    "empty_dashboard_state",
    "sort_station_threshold_views",
]

#: Default station shown first: Bewdley, the long-record Severn gauge
#: (EA Hydrology flow 1921-2026, level 1970-2026; DATA_AUDIT.md).
DEFAULT_STATION_NAME = "Bewdley"

#: Non-tidal study reach; the tidal Gloucester-Sharpness reach is
#: excluded from prediction.
STUDY_REACH = "River Severn (non-tidal), Montford to Haw Bridge, England"


def _as_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Station flow-threshold comparison (bankfull / QMED / Q05, m3/s)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class StationThresholdView:
    station_id: Optional[str]
    station_name: Optional[str]
    flow_m3s: Optional[float]
    water_level_m: Optional[float]
    bankfull_flow_m3s: Optional[float]
    qmed_flow_m3s: Optional[float]
    q05_flow_m3s: Optional[float]
    # bankfull - flow; negative means flow is above bankfull.
    margin_to_bankfull_m3s: Optional[float]
    flow_to_bankfull_ratio: Optional[float]
    # "above_bankfull" | "at_bankfull" | "below_bankfull" | "unknown"
    status: str
    datum: Optional[str]
    freshness: FreshnessAssessment
    warnings: Tuple[str, ...] = ()

    @property
    def status_label(self) -> str:
        return {
            "above_bankfull": "Above bankfull flow",
            "at_bankfull": "At bankfull flow",
            "below_bankfull": "Below bankfull flow",
            "unknown": "Unknown — insufficient verified data",
        }[self.status]


def build_station_threshold_view(
    record: Mapping[str, Any],
    *,
    now: Optional[datetime] = None,
    thresholds: Optional[FreshnessThresholds] = None,
) -> StationThresholdView:
    """Build one Severn station row from a mapping; missing stays missing.

    Expected keys (all optional except identity): ``station_id``,
    ``station_name``, ``flow_m3s``, ``water_level_m``, ``datum``,
    ``bankfull_flow_m3s``, ``qmed_flow_m3s``, ``q05_flow_m3s``,
    ``mode``, ``observed_at``, ``ingested_at``.

    Status is defined only when both flow and the bankfull threshold
    are present; a level-only record stays ``unknown`` rather than
    being compared against a flow threshold in different units.
    """
    flow = _as_float(record.get("flow_m3s"))
    level = _as_float(record.get("water_level_m"))
    bankfull = _as_float(record.get("bankfull_flow_m3s"))
    qmed = _as_float(record.get("qmed_flow_m3s"))
    q05 = _as_float(record.get("q05_flow_m3s"))
    warnings = []

    margin: Optional[float] = None
    ratio: Optional[float] = None
    status = "unknown"
    if flow is None:
        warnings.append("Flow missing (never treated as zero).")
    if bankfull is None:
        warnings.append("Bankfull threshold missing for this station.")
    if flow is not None and bankfull is not None:
        if bankfull <= 0:
            warnings.append("Bankfull threshold is not positive; comparison refused.")
        else:
            margin = bankfull - flow
            ratio = flow / bankfull
            if margin < 0:
                status = "above_bankfull"
            elif margin == 0:
                status = "at_bankfull"
            else:
                status = "below_bankfull"

    freshness = classify_freshness(
        record.get("mode"),
        record.get("observed_at"),
        record.get("ingested_at"),
        now=now,
        thresholds=thresholds,
    )
    return StationThresholdView(
        station_id=record.get("station_id"),
        station_name=record.get("station_name"),
        flow_m3s=flow,
        water_level_m=level,
        bankfull_flow_m3s=bankfull,
        qmed_flow_m3s=qmed,
        q05_flow_m3s=q05,
        margin_to_bankfull_m3s=margin,
        flow_to_bankfull_ratio=ratio,
        status=status,
        datum=record.get("datum"),
        freshness=freshness,
        warnings=tuple(warnings),
    )


def sort_station_threshold_views(
    views: Sequence[StationThresholdView],
) -> Tuple[StationThresholdView, ...]:
    """Most urgent first: above bankfull (largest exceedance), then
    closest to bankfull, unknown last. Deterministic tie-break on
    station id."""
    rank = {"above_bankfull": 0, "at_bankfull": 1, "below_bankfull": 2, "unknown": 3}

    def key(view: StationThresholdView):
        margin = view.margin_to_bankfull_m3s
        return (rank[view.status],
                margin if margin is not None else float("inf"),
                view.station_id or "")

    return tuple(sorted(views, key=key))


# --------------------------------------------------------------------------
# Rainfall
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RainfallView:
    available: bool
    accumulation_mm: Optional[float]
    window_hours: Optional[float]
    product: Optional[str]  # EA gauge / NRFA catchment / IMERG label from producer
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
                "No rainfall record available. Severn rainfall comes "
                "from EA rain gauges and NRFA catchment series; IMERG "
                "satellite rainfall is an optional ablation input and "
                "is not yet validated (DATA_AUDIT.md)."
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
# Prediction availability (next-water-day bankfull/QMED exceedance)
# --------------------------------------------------------------------------

PREDICTION_TASKS = (
    "next_water_day_bankfull_exceedance",
    "next_water_day_qmed_exceedance",
    # Primary served task: daily-max flow >= min(bankfull, QMED)
    # where both published, else the published threshold.
    "next_water_day_primary_bankfull_qmed_exceedance",
)


@dataclass(frozen=True)
class PredictionAvailabilityView:
    available: bool
    task: str
    probability: Optional[float]  # Platt-calibrated when served
    station_id: Optional[str]
    station_name: Optional[str]
    reason: str
    blockers: Tuple[str, ...] = ()
    # Live-serving metadata (None for gated/synthetic records).
    model_version: Optional[str] = None
    operating_threshold: Optional[float] = None
    above_operating_threshold: Optional[bool] = None
    raw_score: Optional[float] = None
    source: Optional[str] = None
    issue_time: Optional[datetime] = None
    feature_day: Optional[str] = None
    label_day: Optional[str] = None
    warnings: Tuple[str, ...] = ()


def build_prediction_view(
    record: Optional[Mapping[str, Any]] = None,
    *,
    gated: bool = True,
    task: str = "next_water_day_bankfull_exceedance",
) -> PredictionAvailabilityView:
    """Next-water-day bankfull/QMED exceedance prediction availability.

    While ``gated`` is true (no serving source configured), any
    probability in the record is discarded and the prediction is
    reported unavailable.  Ungated, a probability is shown only for a
    ``served`` record with a value in [0, 1] and a known task; an
    ``insufficient_data`` record (stale/missing core inputs at serving
    time) shows its reasons and no probability.  Tidal-reach stations
    are outside the prediction scope.
    """
    station_id = (record or {}).get("station_id")
    station_name = (record or {}).get("station_name") or DEFAULT_STATION_NAME
    record_task = (record or {}).get("task") or task
    if record_task not in PREDICTION_TASKS:
        return PredictionAvailabilityView(
            False, str(record_task), None, station_id, station_name,
            f"Unknown prediction task {record_task!r}; not displayed.", (),
        )
    if gated:
        return PredictionAvailabilityView(
            available=False,
            task=record_task,
            probability=None,
            station_id=station_id,
            station_name=station_name,
            reason=(
                "No live prediction probability is served in this "
                "state: no prediction serving source is configured "
                "for this dashboard process. The served model "
                "artifact (results/prediction/serving_model.json) "
                "and scripts/serve_prediction.py provide the live "
                "path; set PREDICTION_SERVING_SOURCE=warehouse "
                "(default when POSTGRES_* is configured), "
                "ea_realtime or ea_hydrology to enable the panel. "
                "The task is next-water-day primary bankfull/QMED "
                "exceedance on the non-tidal Severn (Montford to Haw "
                "Bridge); the tidal Gloucester-Sharpness reach is "
                "excluded from prediction."
            ),
            blockers=(
                "Serving source not configured; no live probability "
                "is fabricated",
            ),
        )
    if not record:
        return PredictionAvailabilityView(
            False, record_task, None, None, station_name,
            "No prediction record available.", (),
        )
    metadata = {
        "model_version": record.get("model_version"),
        "operating_threshold": _as_float(
            record.get("operating_threshold_calibrated",
                       record.get("operating_threshold"))),
        "above_operating_threshold": record.get(
            "above_operating_threshold"),
        "raw_score": _as_float(record.get("raw_score")),
        "source": record.get("source"),
        "issue_time": record.get("issue_time"),
        "feature_day": record.get("feature_day"),
        "label_day": record.get("label_day"),
        "warnings": tuple(record.get("warnings") or ()),
    }
    if record.get("status") == "insufficient_data":
        reasons = tuple(record.get("reasons") or ())
        return PredictionAvailabilityView(
            False, record_task, None, station_id, station_name,
            "Insufficient data: no live prediction probability is "
            "served for "
            f"{station_name} (feature water day "
            f"{record.get('feature_day')}, label water day "
            f"{record.get('label_day')}, source "
            f"{record.get('source')}).",
            blockers=reasons + tuple(record.get("source_notes") or ()),
            **metadata,
        )
    probability = _as_float(record.get("probability_calibrated",
                                     record.get("probability")))
    if probability is None or not 0.0 <= probability <= 1.0:
        return PredictionAvailabilityView(
            False, record_task, None, station_id, station_name,
            "Prediction probability missing or outside [0, 1]; not displayed.", (),
        )
    return PredictionAvailabilityView(
        True, record_task, probability, station_id, station_name,
        "Calibrated probability served by the prediction artifact "
        "from complete-water-day inputs.", (), **metadata,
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
        nodes |= {str(source), str(target)}
    if not rows:
        return GraphEvidenceView(
            False, (), 0,
            "No verified knowledge-graph relationships available yet. "
            "Severn station/flood-area relationships are shown only "
            "from ingested, provenanced records.",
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
            "Hybrid Graph-RAG answer not available yet: no evaluated "
            "result record has been supplied. The evidence corpus is "
            "built from EA Historic Flood Warnings (2006-2026, Open "
            "Government Licence) and Severn flood reports with "
            "per-source rights recorded (docs/DATA_ACCESS_AND_LICENCES.md).",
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
# Data-access status and aggregate state
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class AccessBlockerView:
    source: str
    # "available" | "restricted" | "optional" | "pending" | "unknown"
    status: str
    gate: str
    required_action: str


def default_access_blockers() -> Tuple[AccessBlockerView, ...]:
    """Data-access and verification status exactly as audited.

    These are documented project facts (DATA_AUDIT.md and
    docs/DATA_ACCESS_AND_LICENCES.md), not live probe results; the
    dashboard labels them as audit-recorded status.
    """
    return (
        AccessBlockerView(
            "Environment Agency real-time flood monitoring", "available",
            "Open data under the Open Government Licence: 22 Severn "
            "stations listed, 20 active; Bewdley station reference "
            "2001; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary).",
            "Ingest with OGL attribution; keep observed/published/"
            "ingested timestamps separate.",
        ),
        AccessBlockerView(
            "Environment Agency Hydrology archive", "available",
            "Open data under the Open Government Licence. Bewdley "
            "flow record 1921-2026 and level record 1970-2026.",
            "Use for historical training/replay, always labelled "
            "historical_replay, never live.",
        ),
        AccessBlockerView(
            "NRFA peak-flow thresholds and catchment rainfall", "restricted",
            "Bewdley bankfull 420 m3/s, QMED 341.471 m3/s, Q05 "
            "207 m3/s; Haw Bridge bankfull 460 m3/s. Raw NRFA data "
            "redistribution is restricted.",
            "Keep raw NRFA files in the gitignored local cache; "
            "publish only derived thresholds with citation.",
        ),
        AccessBlockerView(
            "EA Historic Flood Warnings (2006-2026)", "available",
            "Open Government Licence; warning corpus for the "
            "evidence/RAG layer across the 64 Severn flood areas (exact riverOrSea=River Severn).",
            "Preserve warning area, severity and issue timestamps "
            "with OGL attribution.",
        ),
        AccessBlockerView(
            "NASA GPM IMERG rainfall", "optional",
            "Optional ablation input only; not yet validated against "
            "EA gauges / NRFA catchment rainfall for the Severn.",
            "Validate on a small Severn subset before any use in "
            "features; never a primary rainfall source here.",
        ),
        AccessBlockerView(
            "Prediction and RAG results", "available",
            "Offline evaluated results are committed in "
            "results/prediction/ and results/rag/ (2026-12-20) and "
            "shown labelled offline. Live serving uses the "
            "exported logistic artifact "
            "(results/prediction/serving_model.json) from "
            "complete-water-day inputs; stale/missing core inputs "
            "show insufficient-data instead of a probability.",
            "Read REPORT.md for caveats before operational use.",
        ),
        AccessBlockerView(
            "Full-stack service integration", "available",
            "Verified 2026-12-20 in the authoring VM via Podman + "
            "podman-compose with the documented sandbox deviations "
            "(host networking; Redpanda Kafka API in place of "
            "Apache Kafka, which OOMs in that sandbox).",
            "See docs/DOCKER_INTEGRATION_RUNBOOK.md for the exact "
            "evidence and the normal Docker Compose route.",
        ),
    )


@dataclass(frozen=True)
class DashboardState:
    freshness: FreshnessAssessment
    stations: Tuple[StationThresholdView, ...]
    rainfall: RainfallView
    prediction: PredictionAvailabilityView
    graph: GraphEvidenceView
    rag: RagEvidenceView
    blockers: Tuple[AccessBlockerView, ...] = field(default_factory=default_access_blockers)
    study_reach: str = STUDY_REACH
    default_station_name: str = DEFAULT_STATION_NAME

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
    stations = sort_station_threshold_views(
        tuple(
            build_station_threshold_view(r, now=now, thresholds=thresholds)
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
    """The honest default: Severn scope, Bewdley default station, no
    rows, prediction pending, access status shown."""
    return build_dashboard_state(now=now)
