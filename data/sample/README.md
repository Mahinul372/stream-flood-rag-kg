# Sample data: River Severn, England

Small permitted samples fetched 2026-12-20 by
`scripts/severn_fetch_sample.py`. See `sample_manifest.json` for
counts, dates, provenance and thresholds.

| File | Contents | Licence |
| --- | --- | --- |
| `ea_severn_stations.json` | 22 EA real-time stations on the River Severn (20 active) | OGL v3 |
| `ea_bewdley_latest_readings.json` | Latest Bewdley (2001) stage/flow readings at fetch time | OGL v3 |
| `ea_severn_warnings_current.json` | Flood warnings/alerts in force on the Severn at fetch time (0 that day — a normal state) | OGL v3 |
| `ea_severn_flood_areas.json` | 64 flood areas with `riverOrSea` exactly "River Severn" | OGL v3 |
| `ea_hydrology_bewdley_daily_sample.json` | Bewdley daily mean/max flow and daily max level, water days 2024-02-01..2024-02-10, with quality/completeness flags | OGL v3 |
| `sample_manifest.json` | Counts, fetch times, NRFA published thresholds, NRFA sample-window counts | see below |

EA attribution: this uses Environment Agency flood and river level
data from the real-time data API (Beta).

NRFA: Acknowledgement: Data from the UK National River Flow Archive.
Raw NRFA responses (including the small gauged-daily-flow and
catchment-rainfall sample windows) are **not** in this directory:
NRFA terms forbid making the data available for download, so raw
responses stay in `data/cache/nrfa/` (gitignored, ≤30-day TTL) and
only cited threshold metadata and counts appear in the manifest.

Historical samples are labelled `historical_replay`, never live.
