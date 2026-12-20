"""Streamlit dashboard entry point.

Streamlit is imported lazily inside :func:`main`, so this module (and the
pure helpers it uses) can be imported and unit-tested in environments
without Streamlit installed.

Reads latest station observations from PostgreSQL
(gold.station_latest_observation + silver.threshold_history) and graph
relationships from Neo4j when configured via environment; falls back
to an honest empty state otherwise. The prediction panel serves the
exported logistic artifact (results/prediction/serving_model.json)
from complete-water-day inputs: source from
PREDICTION_SERVING_SOURCE (warehouse | ea_realtime | ea_hydrology;
default warehouse when POSTGRES_* is configured, otherwise the panel
is gated). EA sources fetch over the network on render, so they are
explicit opt-in; PREDICTION_CACHE_DIR enables the bounded response
cache. Stale/missing core inputs show insufficient-data, never a
fabricated probability. Includes an interactive Hybrid
Graph-RAG question box over the official corpus/graph seed with cited
extractive answers and insufficient-evidence refusal. No synthetic
demo data is shown; synthetic fixtures exist only in unit tests.

Run (after installing requirements and on a suitable machine)::

    streamlit run dashboard/app.py
"""

from __future__ import annotations

import os
import sys
from typing import Any, Optional

# Allow `streamlit run dashboard/app.py` and `python -m dashboard.app`.
if __package__ in (None, ""):  # pragma: no cover - script-mode shim
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from dashboard.state import FreshnessThresholds
    from dashboard.view_models import (DashboardState, build_dashboard_state,
                                       empty_dashboard_state)
else:
    from .state import FreshnessThresholds
    from .view_models import (DashboardState, build_dashboard_state,
                              empty_dashboard_state)

TITLE = (
    "River Flood Intelligence — River Severn, England "
    "(streaming + Hybrid Graph-RAG research prototype)"
)


def thresholds_from_env(env: Optional[dict] = None) -> FreshnessThresholds:
    """Freshness thresholds from environment, with safe fallbacks.

    Invalid values fall back to defaults rather than crashing the app or
    silently widening the live window.
    """
    source = os.environ if env is None else env
    defaults = FreshnessThresholds()

    def parse(name: str, fallback: float) -> float:
        raw = source.get(name)
        if raw is None or str(raw).strip() == "":
            return fallback
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return fallback
        return value if value >= 0 else fallback

    return FreshnessThresholds(
        live_max_age_seconds=parse(
            "DASHBOARD_LIVE_MAX_AGE_SECONDS", defaults.live_max_age_seconds
        ) or defaults.live_max_age_seconds,
        live_max_ingestion_lag_seconds=parse(
            "DASHBOARD_LIVE_MAX_INGESTION_LAG_SECONDS",
            defaults.live_max_ingestion_lag_seconds,
        ),
        max_clock_skew_seconds=parse(
            "DASHBOARD_MAX_CLOCK_SKEW_SECONDS", defaults.max_clock_skew_seconds
        ),
    )


def _station_records_from_postgres():
    """Latest observations + thresholds from the warehouse, or []."""
    if not os.environ.get("POSTGRES_PASSWORD"):
        return []
    try:
        import psycopg
        conn = psycopg.connect(
            host=os.environ.get("POSTGRES_HOST", "localhost"),
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
            dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
            user=os.environ.get("POSTGRES_USER", "flood_rag"),
            password=os.environ["POSTGRES_PASSWORD"], connect_timeout=3)
        rows = conn.execute(
            """SELECT o.station_id, o.station_name, o.flow_m3s,
                      o.water_level_m, o.datum, o.observed_at,
                      o.ingestion_mode,
                      max(t.threshold_flow_m3s) FILTER
                        (WHERE t.threshold_type='bankfull') AS bankfull,
                      max(t.threshold_flow_m3s) FILTER
                        (WHERE t.threshold_type='qmed') AS qmed,
                      max(t.threshold_flow_m3s) FILTER
                        (WHERE t.threshold_type='q05') AS q05
               FROM gold.station_latest_observation o
               LEFT JOIN silver.threshold_history t
                 ON t.station_id = o.station_id
               GROUP BY o.station_id, o.station_name, o.flow_m3s,
                        o.water_level_m, o.datum, o.observed_at,
                        o.ingestion_mode
               ORDER BY o.station_id""").fetchall()
        conn.close()
    except Exception:
        return []
    return [{"station_id": r[0], "station_name": r[1],
             "flow_m3s": float(r[2]) if r[2] is not None else None,
             "water_level_m": float(r[3]) if r[3] is not None else None,
             "datum": "mASD (station datum)" if r[4] == "station_datum" else r[4],
             "observed_at": r[5], "mode": r[6],
             "bankfull_flow_m3s": float(r[7]) if r[7] is not None else None,
             "qmed_flow_m3s": float(r[8]) if r[8] is not None else None,
             "q05_flow_m3s": float(r[9]) if r[9] is not None else None}
            for r in rows]


def _relationships_from_neo4j(limit=25):
    if not os.environ.get("NEO4J_PASSWORD"):
        return []
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.environ.get("NEO4J_USER", "neo4j"),
                  os.environ["NEO4J_PASSWORD"]),
            connection_timeout=3)
        with driver.session() as session:
            rows = session.run(
                "MATCH (a)-[r]->(b) RETURN coalesce(a.station_name,"
                "a.flood_area_name,a.river_name,a.location_name,a.title,"
                "labels(a)[0]) AS source, type(r) AS relation, "
                "coalesce(b.station_name,b.flood_area_name,b.river_name,"
                "b.location_name,b.title,labels(b)[0]) AS target "
                "LIMIT $limit", limit=limit).data()
        driver.close()
        return rows
    except Exception:
        return []


def _prediction_record():
    """Live serving record for the default station, or None if gated.

    Source selection: PREDICTION_SERVING_SOURCE wins; otherwise the
    warehouse when POSTGRES_PASSWORD is configured (fast, local);
    otherwise gated (no network fetch is sprung on the reader).
    Fetch/serve failures degrade to an insufficient-data record with
    the reason, never to an invented probability.
    """
    source = os.environ.get("PREDICTION_SERVING_SOURCE", "").strip().lower()
    if not source:
        source = "warehouse" if os.environ.get("POSTGRES_PASSWORD") else ""
    if source not in ("warehouse", "ea_realtime", "ea_hydrology"):
        return None
    station_key = os.environ.get(
        "PREDICTION_STATION", "bewdley").strip().lower() or "bewdley"
    try:
        from datetime import datetime, timedelta, timezone

        from prediction.serving import (
            LOOKBACK_DAYS,
            current_water_day,
            fetch_ea_hydrology_series,
            fetch_ea_realtime_series,
            load_artifact,
            serve_from_daily_series,
            warehouse_daily_series,
        )

        artifact = load_artifact(
            os.environ.get("PREDICTION_ARTIFACT") or None)
        fetch_started = datetime.now(timezone.utc)
        notes = []
        http = None
        cache_dir = os.environ.get("PREDICTION_CACHE_DIR")
        if cache_dir and source != "warehouse":
            from ingestion.http_client import BoundedHttpClient
            http = BoundedHttpClient(
                cache_dir=cache_dir, cache_ttl_days=1,
                timeout_seconds=20.0, max_retries=1)
        if source == "warehouse":
            import psycopg
            from ingestion.severn import SEVERN_STATIONS
            station = next(s for s in SEVERN_STATIONS
                           if s.key == station_key)
            ids = [station.ea_realtime_id]
            if station.upstream_key:
                ids.append(next(s.ea_realtime_id for s in SEVERN_STATIONS
                                if s.key == station.upstream_key))
            feature_day = current_water_day(fetch_started) - timedelta(days=1)
            conn = psycopg.connect(
                host=os.environ.get("POSTGRES_HOST", "localhost"),
                port=int(os.environ.get("POSTGRES_PORT", "5432")),
                dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
                user=os.environ.get("POSTGRES_USER", "flood_rag"),
                password=os.environ["POSTGRES_PASSWORD"],
                connect_timeout=3)
            try:
                cursor = conn.execute(
                    """SELECT station_id, water_day, observation_count,
                              mean_flow_m3s, max_flow_m3s
                       FROM gold.station_daily_summary
                       WHERE station_id = ANY(%s)
                         AND water_day BETWEEN %s AND %s
                       ORDER BY station_id, water_day""",
                    (ids, feature_day - timedelta(days=LOOKBACK_DAYS),
                     feature_day))
                columns = [d.name for d in cursor.description]
                rows = [dict(zip(columns, row))
                        for row in cursor.fetchall()]
            finally:
                conn.close()
            issue_time = datetime.now(timezone.utc)
            series = warehouse_daily_series(rows, fetched_at=issue_time)
            if not rows:
                notes.append(
                    "gold.station_daily_summary returned no rows for "
                    "this station/upstream in the lookback window; "
                    "EA real-time serving is available via "
                    "PREDICTION_SERVING_SOURCE=ea_realtime or "
                    "scripts/serve_prediction.py.")
        elif source == "ea_hydrology":
            series = fetch_ea_hydrology_series(
                station_key, issue_time=fetch_started, http=http)
            issue_time = datetime.now(timezone.utc)
        else:
            series, notes = fetch_ea_realtime_series(
                station_key, issue_time=fetch_started, http=http)
            issue_time = datetime.now(timezone.utc)
        result = serve_from_daily_series(
            artifact, series, station_key=station_key,
            issue_time=issue_time, source=source)
        record = result.as_dict()
        record["task"] = (
            "next_water_day_primary_bankfull_qmed_exceedance")
        record["station_id"] = station_key
        record["issue_time"] = result.issue_time
        record["source_notes"] = notes
        return record
    except Exception as exc:  # honest degradation, no fabricated value
        return {
            "status": "insufficient_data",
            "task": "next_water_day_primary_bankfull_qmed_exceedance",
            "station_id": station_key,
            "station_name": station_key,
            "source": source,
            "reasons": [f"Prediction serving failed: {exc}"],
        }


def current_state() -> DashboardState:
    """Warehouse/graph-backed state; honest empty state as fallback."""
    stations = _station_records_from_postgres()
    relationships = _relationships_from_neo4j()
    prediction = _prediction_record()
    if not stations and not relationships and prediction is None:
        return empty_dashboard_state()
    return build_dashboard_state(
        station_records=stations, relationships=relationships,
        prediction_record=prediction,
        prediction_gated=prediction is None)


def _render(st: Any, state: DashboardState) -> None:
    st.set_page_config(page_title="Severn Flood Intelligence", layout="wide")
    st.title(TITLE)
    st.caption(
        f"Research prototype — {state.study_reach}. Default station: "
        f"{state.default_station_name}. The tidal Gloucester-Sharpness "
        "reach is excluded from prediction. Historical replay is "
        "always labelled as replay and never as live data."
    )

    # Freshness banner — the single most important honesty signal.
    banner = f"Data status: {state.freshness.label}. {state.freshness.reason}"
    if state.freshness.is_live:
        st.success(banner)
    elif state.freshness.status.value in ("historical_replay", "synthetic_test"):
        st.warning(banner)
    else:
        st.info(banner)

    st.header("Data access and verification status")
    st.write(
        "Recorded in DATA_AUDIT.md and docs/DATA_ACCESS_AND_LICENCES.md; "
        "these are audit findings, not live probe results."
    )
    for blocker in state.blockers:
        st.write(
            f"- **{blocker.source}** [{blocker.status}]: {blocker.gate} "
            f"Required action: {blocker.required_action}"
        )

    st.header("Monitoring")
    st.write(
        "Pipeline: EA ingestion worker -> Kafka topics "
        "(river_observations / flood_reports / dead_letter) -> "
        "consumer worker -> PostgreSQL bronze/silver/gold (dbt) + "
        "Neo4j. Integration evidence: "
        "docs/DOCKER_INTEGRATION_RUNBOOK.md."
    )

    st.header("Station flow vs bankfull / QMED / Q05 thresholds")
    if state.stations:
        st.table(
            [
                {
                    "Station": s.station_name or s.station_id or "unknown",
                    "Flow (m3/s)": s.flow_m3s,
                    "Water level (m)": s.water_level_m,
                    "Bankfull (m3/s)": s.bankfull_flow_m3s,
                    "QMED (m3/s)": s.qmed_flow_m3s,
                    "Q05 (m3/s)": s.q05_flow_m3s,
                    "Margin to bankfull (m3/s)": s.margin_to_bankfull_m3s,
                    "Status": s.status_label,
                    "Freshness": s.freshness.label,
                }
                for s in state.stations
            ]
        )
    else:
        st.write(
            "No station observations supplied yet. EA Severn data is "
            "open (OGL); no rows are shown rather than invented."
        )

    st.header("Rainfall")
    if state.rainfall.available:
        st.metric(
            f"Accumulation over {state.rainfall.window_hours:g} h (mm)",
            state.rainfall.accumulation_mm,
        )
        st.caption(
            f"Product: {state.rainfall.product or 'unspecified'} · "
            f"{state.rainfall.freshness.label}"
        )
    else:
        st.write(state.rainfall.reason)

    st.header("Next-water-day bankfull/QMED exceedance prediction")
    prediction = state.prediction
    if prediction.available:
        st.metric(
            f"Calibrated probability of primary exceedance at "
            f"{prediction.station_name} on water day "
            f"{prediction.label_day or 'next'}",
            (f"{prediction.probability:.2%}"
             if prediction.probability >= 0.0001
             else f"{prediction.probability:.2e}"),
        )
        details = []
        if prediction.operating_threshold is not None:
            details.append(
                f"operating threshold "
                f"{prediction.operating_threshold:.2%} "
                f"({'above' if prediction.above_operating_threshold else 'below'} "
                "threshold)")
        if prediction.model_version:
            details.append(f"model {prediction.model_version}")
        if prediction.source:
            details.append(f"source {prediction.source}")
        if prediction.feature_day:
            details.append(
                f"feature water day {prediction.feature_day} "
                "(complete water days only)")
        if prediction.issue_time is not None:
            details.append(
                f"issued {prediction.issue_time.isoformat()}")
        if details:
            st.caption(" · ".join(details))
        st.write(prediction.reason)
    else:
        st.write(prediction.reason)
        for item in prediction.blockers:
            st.write(f"- {item}")
        if prediction.model_version or prediction.source:
            st.caption(
                f"model {prediction.model_version or 'unknown'} · "
                f"source {prediction.source or 'unconfigured'} · "
                f"operating threshold "
                f"{prediction.operating_threshold}")
    for warning in prediction.warnings:
        st.write(f"- Warning: {warning}")

    st.header("Knowledge graph evidence")
    if state.graph.available:
        st.write(f"{state.graph.node_count} nodes in supplied relationships.")
        for rel in state.graph.relationships:
            st.write(f"- {rel.source} —{rel.relation}→ {rel.target}")
    else:
        st.write(state.graph.reason)

    st.header("Ask Hybrid Graph-RAG (full hybrid configuration)")
    question = st.text_input(
        "Question over the official Severn corpus and knowledge graph",
        value="Which station is upstream of Bewdley?")
    if st.button("Ask") and question.strip():
        try:
            from rag.answer import ExtractiveAnswerComposer
            from rag.configurations import RetrievalConfig
            from rag.severn import build_severn_configurations
            retriever = build_severn_configurations()[
                RetrievalConfig.D_FULL_HYBRID]
            evidence = retriever.retrieve(question, top_k=5)
            answer = ExtractiveAnswerComposer(
                min_score=0.25).compose(question, evidence)
            st.write(answer.text)
            for citation in answer.citations:
                st.write(f"- [{citation.label}] {citation.title} "
                         f"({citation.source}) {citation.url or ''}")
        except Exception as exc:  # honest failure, no fabricated answer
            st.write(f"RAG unavailable: {exc}")

    st.header("Offline evaluated results (not live serving)")
    try:
        import json as _json
        from pathlib import Path as _Path
        _root = _Path(__file__).resolve().parents[1]
        _pred = _json.loads((_root / "results/prediction/metrics.json")
                            .read_text(encoding="utf-8"))
        _rag = _json.loads((_root / "results/rag/metrics.json")
                           .read_text(encoding="utf-8"))
        st.write(
            "Prediction (offline protocol model, chronological test "
            "split; the panel above serves the refit artifact): "
            "primary next-water-day "
            "exceedance test average precision gradient boosting "
            f"{_pred['tasks']['primary']['test']['ml_gradient_boosting']['average_precision']:.3f}, "
            "logistic "
            f"{_pred['tasks']['primary']['test']['ml_logistic']['average_precision']:.3f}, "
            "persistence "
            f"{_pred['tasks']['primary']['test']['persistence_baseline']['average_precision']:.3f}. "
            "See results/prediction/README.md for calibration, "
            "event-blocked and station-held-out caveats.")
        _acc = {c["config"]: c["answer_accuracy"]
                for c in _rag["configurations"]}
        st.write(
            "Hybrid Graph-RAG benchmark (offline, 40 questions): "
            f"vector {_acc.get('A_vector')}, vector+SQL "
            f"{_acc.get('B_vector_sql')}, vector+graph "
            f"{_acc.get('C_vector_graph')}, full hybrid "
            f"{_acc.get('D_full_hybrid')} answer accuracy. Vector "
            "retrieval is sparse BM25 (lexical), not semantic "
            "embeddings; see results/rag/README.md.")
    except Exception as exc:
        st.write(f"Offline results unavailable: {exc}")

    st.header("Hybrid Graph-RAG evidence and citations")
    if state.rag.status == "answered":
        st.write(state.rag.answer)
        st.subheader("Citations")
        for citation in state.rag.citations:
            st.write(
                f"- {citation.title or 'Untitled'} "
                f"({citation.source_organisation or 'source unspecified'})"
                + (f" — {citation.url}" if citation.url_is_valid else "")
            )
    else:
        st.write(state.rag.reason)


def main(argv: Optional[list] = None) -> int:
    """Entry point. Returns 2 with instructions if Streamlit is absent."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--help" in args or "-h" in args:
        print(__doc__)
        return 0
    try:
        import streamlit as st  # lazy: not required to import this module
    except ImportError:
        print(
            "Streamlit is not installed in this environment, so the "
            "dashboard cannot start here. Install requirements.txt on a "
            "suitable machine, then run: streamlit run dashboard/app.py\n"
            "No data is being shown or claimed in the meantime "
            "(see DATA_AUDIT.md).",
            file=sys.stderr,
        )
        return 2
    _render(st, current_state())
    return 0


def _running_under_streamlit() -> bool:
    """True when Streamlit's script runner is executing this file.

    Checked via ``sys.modules`` so importing this module never pulls in
    Streamlit. Under ``streamlit run`` (and AppTest) the runner owns
    the process: raising ``SystemExit`` there aborts the script run
    mid-flight (AppTest then fails on its internal session-state key),
    so the entry point must simply return. Plain CLI execution
    (``python -m dashboard.app``) keeps the exit-code contract.
    """
    streamlit = sys.modules.get("streamlit")
    if streamlit is None:
        return False
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
    except Exception:  # pragma: no cover - unexpected Streamlit layout
        return False
    return get_script_run_ctx(suppress_warning=True) is not None


if __name__ == "__main__":
    if _running_under_streamlit():
        main()
    else:
        raise SystemExit(main())
