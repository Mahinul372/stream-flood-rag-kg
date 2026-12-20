#!/usr/bin/env python3
"""Build the derived River Severn prediction dataset.

Fetches, with bounded chunked requests and on-disk caching under
``data/cache/`` (never committed):

* EA Hydrology daily mean flow, daily max flow and daily max level
  for Montford, Buildwas, Bewdley, Saxons Lode and Haw Bridge;
* NRFA published bankfull/QMED/Q05 thresholds for the same stations
  (raw NRFA response stays in ``data/cache/nrfa``; only the cited
  threshold values enter the manifest).

Writes derived features/labels/target-ratios only to
``data/processed/severn_prediction_dataset.csv`` plus
``data/processed/dataset_manifest.json`` with provenance, counts,
date ranges, quality tallies and drop reasons.  No bulk raw series
is written to ``data/processed``.

Defaults: label days 1990-10-01..2025-06-29 (features need a short
lookback before the first label day, fetched automatically).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingestion.ea_hydrology import EAHydrologyClient  # noqa: E402
from ingestion.http_client import BoundedHttpClient  # noqa: E402
from ingestion.nrfa import NRFAClient  # noqa: E402
from ingestion.severn import (  # noqa: E402
    EA_OGL_LICENCE,
    NRFA_ACKNOWLEDGEMENT,
    SEVERN_STATIONS,
)
from prediction.dataset import (  # noqa: E402
    build_rows,
    index_series,
    rows_to_csv,
    summarise_rows,
)

ROOT = Path(__file__).resolve().parent.parent
SERIES = ("flow_mean_daily", "flow_max_daily", "level_max_daily")
LOOKBACK_DAYS = 10


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-label-day", default="1990-10-01")
    parser.add_argument("--end-label-day", default="2025-06-29")
    parser.add_argument("--cache-dir", default=str(ROOT / "data" / "cache"))
    parser.add_argument("--output-dir", default=str(ROOT / "data" / "processed"))
    args = parser.parse_args()

    start_label = date.fromisoformat(args.start_label_day)
    end_label = date.fromisoformat(args.end_label_day)
    fetch_start = start_label - timedelta(days=LOOKBACK_DAYS + 1)
    cache_dir = Path(args.cache_dir)
    output_dir = Path(args.output_dir)

    ea = EAHydrologyClient(BoundedHttpClient(
        cache_dir=cache_dir / "ea_hydrology", cache_ttl_days=30))
    nrfa = NRFAClient(cache_dir=cache_dir / "nrfa", cache_ttl_days=30)

    thresholds_list, nrfa_response = nrfa.thresholds(
        [station.nrfa_id for station in SEVERN_STATIONS])
    thresholds = {t.station_key: t for t in thresholds_list}
    missing = [s.key for s in SEVERN_STATIONS if s.key not in thresholds]
    if missing:
        raise SystemExit(f"NRFA thresholds missing for {missing}")

    records_by_key = {}
    series_manifest = {}
    for station in SEVERN_STATIONS:
        for series in SERIES:
            records, responses = ea.daily_readings(
                station, series, start=fetch_start, end=end_label)
            records_by_key[(station.key, series)] = records
            present = [r for r in records if r.value is not None]
            series_manifest[f"{station.key}:{series}"] = {
                "measure": station.hydrology_measure[series],
                "records_returned": len(records),
                "values_present": len(present),
                "first_water_day": records[0].water_day.isoformat() if records else None,
                "last_water_day": records[-1].water_day.isoformat() if records else None,
                "quality_counts": dict(Counter(r.quality for r in records)),
                "completeness_counts": dict(Counter(r.completeness for r in records)),
                "requests": len(responses),
                "requests_from_cache": sum(1 for r in responses if r.from_cache),
            }
            print(f"{station.key} {series}: {len(records)} records, "
                  f"{len(present)} values")

    rows, drops = build_rows(
        index_series(records_by_key), thresholds,
        start_label_day=start_label, end_label_day=end_label)
    output_dir.mkdir(parents=True, exist_ok=True)
    dataset_path = output_dir / "severn_prediction_dataset.csv"
    rows_to_csv(rows, dataset_path)

    manifest = {
        "dataset": dataset_path.name,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "reach": [station.key for station in SEVERN_STATIONS],
        "tidal_reach_excluded": True,
        "label_day_range": [start_label.isoformat(), end_label.isoformat()],
        "fetch_water_day_range": [fetch_start.isoformat(), end_label.isoformat()],
        "issue_time": "09:00 UTC at start of label water day",
        "features_use": "complete water days <= feature day (label day - 1) only",
        "sources": {
            "ea_hydrology": {
                "base_url": "https://environment.data.gov.uk/hydrology",
                "licence": EA_OGL_LICENCE,
                "series": series_manifest,
            },
            "nrfa_thresholds": {
                "base_url": "https://nrfaapps.ceh.ac.uk/nrfa/ws",
                "acknowledgement": NRFA_ACKNOWLEDGEMENT,
                "raw_response_location": "data/cache/nrfa (gitignored, <=30d TTL)",
                "fetched_at_utc": nrfa_response.fetched_at.isoformat(),
                "from_cache": nrfa_response.from_cache,
                "thresholds": [thresholds[s.key].as_dict()
                               for s in SEVERN_STATIONS],
            },
        },
        "summary": summarise_rows(rows),
        "dropped_rows_by_reason": dict(sorted(drops.items())),
        "notes": [
            "Processed CSV holds derived features, labels and target "
            "ratios only; bulk raw series remain in data/cache.",
            "Missing/Suspect daily values are treated as missing, never zero.",
            "Saxons Lode has no published QMED; its qmed label is empty "
            "and its primary threshold is bankfull alone.",
        ],
    }
    manifest_path = output_dir / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n",
                             encoding="utf-8")
    print(f"wrote {dataset_path} ({len(rows)} rows)")
    print(f"wrote {manifest_path}")
    print(json.dumps(manifest["summary"]["by_split"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
