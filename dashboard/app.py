"""Streamlit dashboard entry point.

Streamlit is imported lazily inside :func:`main`, so this module (and the
pure helpers it uses) can be imported and unit-tested in environments
without Streamlit installed.

Default behaviour is an honest empty state for the River Severn study
reach (non-tidal, Montford to Haw Bridge; default station Bewdley): no
station rows, no rainfall value, no prediction probability, no graph
relationships, and no RAG answer are shown until real records are
supplied. There is deliberately **no synthetic demo mode and no demo
data** in this app; synthetic fixtures exist only in unit tests,
labelled as such. Service integration is unverified (no Docker in
the VM); see DATA_AUDIT.md.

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
    from dashboard.view_models import DashboardState, empty_dashboard_state
else:
    from .state import FreshnessThresholds
    from .view_models import DashboardState, empty_dashboard_state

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


def current_state() -> DashboardState:
    """State shown by the app today: honestly empty.

    Wiring this to the warehouse/graph/RAG layers supplies real Severn
    records; until then no rows are fabricated to fill the page.
    """
    return empty_dashboard_state()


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
        "No streaming metrics shown: service integration is "
        "unverified (no Docker in the VM). Throughput, latency, "
        "consumer-lag, duplicate/malformed-rate, and recovery checks "
        "are implemented as pure helpers in the monitoring package."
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
    if state.prediction.available:
        st.metric(
            "Probability of exceedance on the next water day "
            f"({state.prediction.task})",
            state.prediction.probability,
        )
    else:
        st.write(state.prediction.reason)
        for item in state.prediction.blockers:
            st.write(f"- {item}")

    st.header("Knowledge graph evidence")
    if state.graph.available:
        st.write(f"{state.graph.node_count} nodes in supplied relationships.")
        for rel in state.graph.relationships:
            st.write(f"- {rel.source} —{rel.relation}→ {rel.target}")
    else:
        st.write(state.graph.reason)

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
