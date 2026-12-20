#!/usr/bin/env python3
"""Serve one live next-water-day exceedance probability (CLI).

Fetches the latest complete-water-day inputs from the chosen source,
builds the training-identical features, and prints the calibrated
probability with its operating threshold, model version, issue/feature/
label days and per-input availability -- or an explicit
``insufficient_data`` result with reasons.  Nothing is fabricated: a
stale or missing core input, or a station with no flow measure on the
chosen source (Haw Bridge on EA real-time), yields no probability.

Sources (see ``prediction/serving.py`` for the verified state of each):

* ``ea_realtime`` (default): EA real-time 15-minute flow aggregated to
  complete water days.  Provisional data; level excluded (datum
  mismatch with training).
* ``ea_hydrology``: training-identical qualified daily series.
* ``warehouse``: ``gold.station_daily_summary`` via POSTGRES_* env
  (``.env`` is loaded if present; secrets are never printed).

Usage::

    .venv/bin/python scripts/serve_prediction.py [--station bewdley]
        [--source ea_realtime|ea_hydrology|warehouse] [--json]
        [--cache-dir data/cache/ea_realtime]

Exit code 0 when a probability is served, 3 for insufficient data,
2 for usage/fetch errors.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ingestion.severn import SEVERN_STATIONS  # noqa: E402
from prediction.serving import (  # noqa: E402
    LOOKBACK_DAYS,
    current_water_day,
    fetch_ea_hydrology_series,
    fetch_ea_realtime_series,
    load_artifact,
    serve_from_daily_series,
    warehouse_daily_series,
)


def _load_dotenv() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(),
                                  value.strip().strip('"').strip("'"))


def _warehouse_rows(station_key: str, issue_time: datetime):
    import psycopg  # only needed for this source

    station = next(s for s in SEVERN_STATIONS if s.key == station_key)
    ids = [station.ea_realtime_id]
    if station.upstream_key:
        ids.append(next(s.ea_realtime_id for s in SEVERN_STATIONS
                        if s.key == station.upstream_key))
    feature_day = current_water_day(issue_time) - timedelta(days=1)
    conn = psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
        user=os.environ.get("POSTGRES_USER", "flood_rag"),
        password=os.environ["POSTGRES_PASSWORD"], connect_timeout=5)
    try:
        cursor = conn.execute(
            """SELECT station_id, water_day, observation_count,
                      mean_flow_m3s, max_flow_m3s
               FROM gold.station_daily_summary
               WHERE station_id = ANY(%s)
                 AND water_day BETWEEN %s AND %s
               ORDER BY station_id, water_day""",
            (ids, feature_day - timedelta(days=LOOKBACK_DAYS), feature_day))
        columns = [d.name for d in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", default="bewdley",
                        choices=[s.key for s in SEVERN_STATIONS])
    parser.add_argument("--source", default="ea_realtime",
                        choices=("ea_realtime", "ea_hydrology", "warehouse"))
    parser.add_argument("--artifact", default=None)
    parser.add_argument("--cache-dir", default=None,
                        help="optional EA response cache directory "
                             "(e.g. data/cache/ea_realtime)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    artifact = load_artifact(args.artifact)
    notes: list[str] = []
    fetch_started = datetime.now(timezone.utc)
    try:
        if args.source == "warehouse":
            _load_dotenv()
            if not os.environ.get("POSTGRES_PASSWORD"):
                print("POSTGRES_PASSWORD not configured; cannot query "
                      "the warehouse.", file=sys.stderr)
                return 2
            rows = _warehouse_rows(args.station, fetch_started)
            issue_time = datetime.now(timezone.utc)
            series = warehouse_daily_series(rows, fetched_at=issue_time)
            if not rows:
                notes.append(
                    "gold.station_daily_summary returned no rows for "
                    "this station/upstream in the lookback window.")
        elif args.source == "ea_hydrology":
            http = None
            if args.cache_dir:
                from ingestion.http_client import BoundedHttpClient
                http = BoundedHttpClient(
                    cache_dir=args.cache_dir, cache_ttl_days=1,
                    timeout_seconds=20.0, max_retries=1)
            series = fetch_ea_hydrology_series(
                args.station, issue_time=fetch_started, http=http)
            issue_time = datetime.now(timezone.utc)
        else:
            http = None
            if args.cache_dir:
                from ingestion.http_client import BoundedHttpClient
                http = BoundedHttpClient(
                    cache_dir=args.cache_dir, cache_ttl_days=1,
                    timeout_seconds=20.0, max_retries=1)
            series, notes = fetch_ea_realtime_series(
                args.station, issue_time=fetch_started, http=http)
            issue_time = datetime.now(timezone.utc)
    except Exception as exc:  # fetch failure is reported, not hidden
        print(f"serving input fetch failed ({args.source}): {exc}",
              file=sys.stderr)
        return 2

    result = serve_from_daily_series(
        artifact, series, station_key=args.station,
        issue_time=issue_time, source=args.source)
    payload = result.as_dict()
    payload["source_notes"] = notes
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"station={result.station_name} source={result.source} "
              f"model={result.model_version}")
        print(f"issue_time_utc={result.issue_time.isoformat()} "
              f"nominal_issue_time_utc="
              f"{result.nominal_issue_time.isoformat()} "
              f"feature_day={result.feature_day} "
              f"label_day={result.label_day}")
        if result.served:
            print(f"probability_calibrated={result.probability:.6f} "
                  f"raw_score={result.raw_score:.6f} "
                  f"operating_threshold={result.operating_threshold:.6f} "
                  f"above_threshold={result.above_operating_threshold}")
        else:
            print("status=insufficient_data (no probability served)")
            for reason in result.reasons:
                print(f"- {reason}")
        for note in notes:
            print(f"note: {note}")
        for warning in result.warnings:
            print(f"warning: {warning}")
    return 0 if result.served else 3


if __name__ == "__main__":
    raise SystemExit(main())
