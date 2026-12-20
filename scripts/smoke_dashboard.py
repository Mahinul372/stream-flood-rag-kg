#!/usr/bin/env python3
"""Headless smoke test for the Streamlit dashboard (no Docker, no services).

What this verifies, and only this:

1. ``dashboard/app.py`` renders under Streamlit's AppTest runner in its
   default honest empty state (no station rows, no metric, no live
   banner, prediction/RAG unavailable).
2. The station-table branch renders from the committed EA sample
   snapshot in ``data/sample/`` (Bewdley latest readings + NRFA derived
   thresholds from the sample manifest), replayed as
   ``historical_replay`` -- a stored snapshot is never labelled live.
3. The rainfall / prediction / graph / RAG render branches execute
   against clearly labelled SYNTHETIC records (branch coverage only;
   these values are not EA/NRFA data and not model results).

It does NOT verify Kafka, PostgreSQL/PostGIS/pgvector, dbt, Neo4j, or
Docker integration; see docs/DOCKER_INTEGRATION_RUNBOOK.md for that.

Usage (from the repo root, Streamlit installed)::

    .venv/bin/python scripts/smoke_dashboard.py [--server] [--port 8599]

``--server`` additionally boots ``streamlit run`` headless, polls
``/_stcore/health``, and terminates it. Exit codes: 0 pass, 1 assertion
failure, 2 Streamlit not installed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    print(f"{status}: {label}" + (f" ({detail})" if detail and not condition else ""))
    if not condition:
        FAILURES.append(label)


def _texts(elements) -> list[str]:
    return [str(e.value) for e in elements]


def smoke_default_app(AppTest) -> None:
    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py"),
                           default_timeout=30).run()
    check("default app: no exception", not list(at.exception),
          str(list(at.exception)))
    check("default app: title rendered",
          any("River Severn" in t for t in _texts(at.title)))
    check("default app: all 7 section headers rendered",
          len(at.header) == 7, f"got {len(at.header)}")
    check("default app: no live (success) banner", not list(at.success))
    check("default app: no-data info banner",
          any("No data" in t for t in _texts(at.info)))
    check("default app: no station table, no metrics",
          len(at.table) == 0 and len(at.metric) == 0)
    body = "\n".join(_texts(at.markdown))
    check("default app: empty-state copy present",
          "No station observations supplied yet" in body
          and "No evaluated prediction result" in body
          and "service integration is unverified" in body)


def _derived_sample_record() -> dict:
    """Bewdley station record derived from the committed EA sample.

    Flow/level/timestamps come from ``ea_bewdley_latest_readings.json``
    (EA, OGL); bankfull/QMED/Q05 from the derived NRFA thresholds in
    ``sample_manifest.json``. The snapshot is replayed, never live.
    """
    readings = json.loads(
        (ROOT / "data/sample/ea_bewdley_latest_readings.json").read_text())
    manifest = json.loads(
        (ROOT / "data/sample/sample_manifest.json").read_text())
    by_param = {r["parameter"]: r for r in readings["readings"]}
    thresholds = next(t for t in manifest["nrfa"]["thresholds"]
                      if t["station_key"] == "bewdley")
    return {
        "station_id": by_param["flow"]["station_id"],
        "station_name": "Bewdley",
        "flow_m3s": by_param["flow"]["value"],
        "water_level_m": by_param["level"]["value"],
        "datum": by_param["level"]["unit"],
        "bankfull_flow_m3s": thresholds["bankfull_flow_m3s"],
        "qmed_flow_m3s": thresholds["qmed_flow_m3s"],
        "q05_flow_m3s": thresholds["q05_flow_m3s"],
        "mode": "historical_replay",  # stored snapshot, not a live feed
        "observed_at": datetime.fromisoformat(by_param["flow"]["observed_at"]),
        "ingested_at": datetime.fromisoformat(readings["fetched_at_utc"]),
    }


def smoke_derived_sample(AppTest) -> None:
    record = _derived_sample_record()
    script = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from datetime import datetime
import streamlit as st
from dashboard.app import _render
from dashboard.view_models import build_dashboard_state

record = {record!r}
record["observed_at"] = datetime.fromisoformat(record["observed_at"])
record["ingested_at"] = datetime.fromisoformat(record["ingested_at"])
state = build_dashboard_state([record], now=record["ingested_at"])
_render(st, state)
"""
    # datetimes are not repr-round-trippable as ISO strings; normalise.
    script = script.replace(repr(record["observed_at"]),
                            repr(record["observed_at"].isoformat()))
    script = script.replace(repr(record["ingested_at"]),
                            repr(record["ingested_at"].isoformat()))
    at = AppTest.from_string(script, default_timeout=30).run()
    check("derived sample: no exception", not list(at.exception),
          str(list(at.exception)))
    check("derived sample: replay warning banner, no live banner",
          any("replay" in t.lower() for t in _texts(at.warning))
          and not list(at.success),
          f"warning={_texts(at.warning)} success={_texts(at.success)}")
    check("derived sample: one station table", len(at.table) == 1)
    if at.table:
        frame = at.table[0].value
        row = frame.iloc[0].to_dict() if hasattr(frame, "iloc") else frame[0]
        check("derived sample: Bewdley flow/thresholds in table",
              float(row["Flow (m3/s)"]) == record["flow_m3s"]
              and float(row["Bankfull (m3/s)"]) == record["bankfull_flow_m3s"]
              and "Below bankfull" in str(row["Status"]),
              str(row))


def smoke_synthetic_branches(AppTest) -> None:
    """Branch coverage only: every value below is synthetic test data."""
    script = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from datetime import datetime, timedelta, timezone
import streamlit as st
from dashboard.app import _render
from dashboard.view_models import build_dashboard_state

now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
state = build_dashboard_state(
    [{{
        "station_id": "SYNTHETIC-SMOKE-1",
        "station_name": "Synthetic smoke-test station",
        "flow_m3s": 100.0, "water_level_m": 2.0,
        "bankfull_flow_m3s": 200.0, "qmed_flow_m3s": 150.0,
        "q05_flow_m3s": 90.0, "mode": "synthetic_test",
        "observed_at": now - timedelta(hours=1),
        "ingested_at": now - timedelta(minutes=5),
    }}],
    rainfall_record={{
        "accumulation_mm": 12.5, "window_hours": 24,
        "product": "SYNTHETIC smoke-test rainfall",
        "mode": "synthetic_test",
        "observed_at": now - timedelta(hours=1),
        "ingested_at": now - timedelta(minutes=5),
    }},
    prediction_record={{"probability": 0.25, "station_id": "SYNTHETIC-SMOKE-1"}},
    prediction_gated=False,  # synthetic branch coverage only, not a result
    relationships=[{{
        "source": "SYNTHETIC-A", "relation": "synthetic_relation",
        "target": "SYNTHETIC-B",
    }}],
    rag_record={{
        "answer": "SYNTHETIC smoke-test answer.",
        "citations": [{{
            "title": "Synthetic citation",
            "source_organisation": "Smoke test",
            "url": "https://example.invalid/synthetic",
        }}],
    }},
    now=now,
)
_render(st, state)
"""
    at = AppTest.from_string(script, default_timeout=30).run()
    check("synthetic branches: no exception", not list(at.exception),
          str(list(at.exception)))
    check("synthetic branches: synthetic warning, no live banner",
          bool(list(at.warning)) and not list(at.success))
    labels = [m.label for m in at.metric]
    check("synthetic branches: rainfall + prediction metrics rendered",
          len(at.metric) == 2, str(labels))
    body = "\n".join(_texts(at.markdown))
    check("synthetic branches: graph + cited RAG rendered",
          "SYNTHETIC-A" in body and "SYNTHETIC smoke-test answer." in body
          and "Synthetic citation" in body)


def smoke_server(port: int) -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run",
         str(ROOT / "dashboard" / "app.py"),
         "--server.headless=true", f"--server.port={port}",
         "--browser.gatherUsageStats=false"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        deadline = time.time() + 60
        health = None
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/_stcore/health",
                        timeout=2) as resp:
                    health = resp.read().decode().strip()
                break
            except OSError:
                time.sleep(1)
        check("headless server: /_stcore/health == ok", health == "ok",
              f"health={health!r} exit={proc.poll()}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", action="store_true",
                        help="also boot `streamlit run` headless and "
                             "poll /_stcore/health")
    parser.add_argument("--port", type=int, default=8599)
    args = parser.parse_args(argv)
    try:
        import streamlit
        from streamlit.testing.v1 import AppTest
    except ImportError:
        print("Streamlit is not installed; install requirements.txt "
              "(or at least 'streamlit>=1.40,<2') and re-run.",
              file=sys.stderr)
        return 2
    print(f"Streamlit {streamlit.__version__} on Python "
          f"{sys.version.split()[0]}; repo {ROOT}")
    smoke_default_app(AppTest)
    smoke_derived_sample(AppTest)
    smoke_synthetic_branches(AppTest)
    if args.server:
        smoke_server(args.port)
    if FAILURES:
        print(f"SMOKE FAILED: {len(FAILURES)} check(s): {FAILURES}")
        return 1
    print("SMOKE PASSED (dashboard rendering only; Kafka/Postgres/"
          "Neo4j/Docker integration NOT verified by this script)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
