#!/usr/bin/env python3
"""Fetch small permitted River Severn samples.

EA data (OGL v3) samples are written to ``data/sample/``:
Severn station list, Bewdley latest readings, current Severn
warnings (may legitimately be empty), Severn flood areas, and a
10-day EA Hydrology daily window for Bewdley.

NRFA data are licence-restricted: thresholds metadata is summarised
as cited values in the manifest, and small gauged-daily-flow /
catchment-rainfall windows are fetched into ``data/cache/nrfa``
only -- their values are never written to ``data/sample``; the
manifest records counts and dates only.

Every request is bounded (explicit limits/date ranges) and cached
under ``data/cache/``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingestion.ea_hydrology import EAHydrologyClient  # noqa: E402
from ingestion.ea_realtime import EARealtimeClient  # noqa: E402
from ingestion.http_client import BoundedHttpClient  # noqa: E402
from ingestion.nrfa import NRFAClient  # noqa: E402
from ingestion.severn import (  # noqa: E402
    EA_OGL_LICENCE,
    NRFA_ACKNOWLEDGEMENT,
    SEVERN_STATIONS,
    STATIONS_BY_KEY,
)

ROOT = Path(__file__).resolve().parent.parent


def _jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "value"):  # DataMode
        return value.value
    raise TypeError(f"not JSON serialisable: {type(value)}")


def _write(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2, default=_jsonable) + "\n",
                    encoding="utf-8")
    print(f"wrote {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", default=str(ROOT / "data" / "cache"))
    parser.add_argument("--output-dir", default=str(ROOT / "data" / "sample"))
    parser.add_argument("--sample-start", default="2024-02-01")
    parser.add_argument("--sample-end", default="2024-02-10")
    args = parser.parse_args()
    cache_dir = Path(args.cache_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    start = date.fromisoformat(args.sample_start)
    end = date.fromisoformat(args.sample_end)

    realtime = EARealtimeClient(BoundedHttpClient(
        cache_dir=cache_dir / "ea_realtime", cache_ttl_days=1))
    hydrology = EAHydrologyClient(BoundedHttpClient(
        cache_dir=cache_dir / "ea_hydrology", cache_ttl_days=30))
    nrfa = NRFAClient(cache_dir=cache_dir / "nrfa", cache_ttl_days=30)

    stations, stations_response = realtime.stations(limit=100)
    bewdley_readings, readings_response = realtime.readings("2001", latest=True)
    warnings, warnings_response = realtime.warnings(
        limit=1000, river_or_sea_contains="Severn")
    flood_areas, areas_response = realtime.flood_areas(limit=200)

    _write(output_dir / "ea_severn_stations.json", {
        "source_url": stations_response.url,
        "fetched_at_utc": stations_response.fetched_at,
        "licence": EA_OGL_LICENCE,
        "count": len(stations),
        "status_counts": dict(Counter(s.status for s in stations)),
        "stations": [asdict(s) for s in stations],
    })
    _write(output_dir / "ea_bewdley_latest_readings.json", {
        "source_url": readings_response.url,
        "fetched_at_utc": readings_response.fetched_at,
        "licence": EA_OGL_LICENCE,
        "count": len(bewdley_readings),
        "readings": [asdict(r) for r in bewdley_readings],
    })
    _write(output_dir / "ea_severn_warnings_current.json", {
        "source_url": warnings_response.url,
        "fetched_at_utc": warnings_response.fetched_at,
        "licence": EA_OGL_LICENCE,
        "filter": "client-side: riverOrSea or description contains 'Severn'",
        "count": len(warnings),
        "warnings": [asdict(w) for w in warnings],
        "note": "Zero current Severn warnings is a normal state, not a failure.",
    })
    _write(output_dir / "ea_severn_flood_areas.json", {
        "source_url": areas_response.url,
        "fetched_at_utc": areas_response.fetched_at,
        "licence": EA_OGL_LICENCE,
        "filter": "riverOrSea exactly 'River Severn'",
        "count": len(flood_areas),
        "note": ("Verified 2026-12-20: 64 exact-match areas; 3 further "
                 "non-tidal areas list 'River Severn, ...' and 18 list "
                 "'Severn Estuary' (tidal, out of scope) in the full list."),
        "flood_areas": [asdict(a) for a in flood_areas],
    })

    bewdley = STATIONS_BY_KEY["bewdley"]
    hydrology_sample = {}
    for series in ("flow_mean_daily", "flow_max_daily", "level_max_daily"):
        records, responses = hydrology.daily_readings(
            bewdley, series, start=start, end=end)
        hydrology_sample[series] = {
            "measure": bewdley.hydrology_measure[series],
            "count": len(records),
            "records": [asdict(r) for r in records],
        }
    _write(output_dir / "ea_hydrology_bewdley_daily_sample.json", {
        "licence": EA_OGL_LICENCE,
        "water_day_range": [start.isoformat(), end.isoformat()],
        "series": hydrology_sample,
    })

    thresholds, thresholds_response = nrfa.thresholds(
        [station.nrfa_id for station in SEVERN_STATIONS])
    nrfa_windows = {}
    for data_type in ("gdf", "cdr"):
        records, response = nrfa.time_series(
            bewdley.nrfa_id, data_type, start=start, end=end)
        values = [r for r in records if r.value is not None]
        nrfa_windows[data_type] = {
            "station_nrfa_id": bewdley.nrfa_id,
            "water_day_range": [start.isoformat(), end.isoformat()],
            "records": len(records),
            "values_present": len(values),
            "quality_counts": dict(Counter(r.quality for r in records)),
            "raw_location": "data/cache/nrfa (gitignored; values not committed)",
            "fetched_at_utc": response.fetched_at,
            "from_cache": response.from_cache,
        }

    manifest = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "reach": [station.key for station in SEVERN_STATIONS],
        "ea_realtime": {
            "licence": EA_OGL_LICENCE,
            "severn_stations": len(stations),
            "severn_stations_active": sum(
                1 for s in stations if s.status == "Active"),
            "bewdley_latest_readings": len(bewdley_readings),
            "bewdley_latest_observed_at": (
                max((r.observed_at for r in bewdley_readings), default=None)),
            "current_severn_warnings": len(warnings),
            "severn_flood_areas_exact_river_or_sea": len(flood_areas),
        },
        "ea_hydrology_bewdley_sample": {
            series: data["count"] for series, data in hydrology_sample.items()
        },
        "nrfa": {
            "acknowledgement": NRFA_ACKNOWLEDGEMENT,
            "licence_guard": ("raw NRFA responses cached only under "
                              "data/cache/nrfa with <=30-day TTL; never "
                              "committed or made available for download"),
            "thresholds_fetched_at_utc": thresholds_response.fetched_at,
            "thresholds": [t.as_dict() for t in thresholds],
            "sample_windows_counts_only": nrfa_windows,
        },
    }
    _write(output_dir / "sample_manifest.json", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
