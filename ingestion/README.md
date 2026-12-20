# Ingestion: River Severn, England

Bounded, provenance-carrying clients for the three official sources.
Scope is the non-tidal main stem Montford → Buildwas → Bewdley →
Saxons Lode → Haw Bridge (`severn.py`); the tidal reach downstream of
Haw Bridge is excluded from prediction.

| Module | Source | Licence |
| --- | --- | --- |
| `ea_realtime.py` | EA real-time flood-monitoring API: stations, 15-minute readings, flood warnings/alerts in force, flood areas | OGL v3; attribution: "this uses Environment Agency flood and river level data from the real-time data API (Beta)" |
| `ea_hydrology.py` | EA Hydrology API: station search, measures, historic daily mean/max flow and daily max/min level with quality/completeness flags | OGL v3 |
| `nrfa.py` | NRFA API: station metadata and published bankfull/QMED/Q05 thresholds, gauged daily flow (`gdf`), catchment daily rainfall (`cdr`) | NRFA terms: no download availability/redistribution without prior agreement; cache a limited volume ≤30 days only. Acknowledgement: Data from the UK National River Flow Archive |

## Rules enforced in code

- **Bounded requests** (`http_client.py`): https + host allow-list,
  explicit `_limit`/date ranges, response-size cap, timeout, retries
  with backoff on 429/5xx only, one request at a time. Daily history
  is chunked (≤5 years per request); there is no fetch-everything mode.
- **NRFA licence guard**: raw NRFA responses are cached only under
  `data/cache/` (TTL ≤30 days, enforced). They are never written to
  `data/sample/`, `data/processed/` or `results/`. `data/cache/` must
  stay gitignored — if it is not in `.gitignore`, add it before any
  commit. Only small cited threshold metadata leaves the cache.
- **Provenance and quality**: every record carries source URL, fetch
  time, licence note, cache flag and response SHA-256, plus the
  source quality/completeness flags verbatim. Missing values are
  `None`, never zero.
- **Replay labelling**: past-period fetches are
  `historical_replay`; near-real-time readings are `live` only when
  fetched within 2 hours of observation, else `delayed`/`historical_replay`.
  Historical replay is never labelled live (`replay.py`, `common/events.py`).
- **Dedupe**: deterministic keys per station/measure/timestamp or
  station/series/water-day; first occurrence wins, duplicates counted.
- **Envelope contract**: level readings and warnings convert to
  `common.events.EventEnvelope`. Flow-only readings stay as typed
  `ReadingRecord`s because the shared `river_observation` payload
  requires a water level and datum — flow is never forced into a
  level field.

## Verified live 2026-12-20

- EA real-time: 22 stations with `riverName=River Severn`, 20 active
  (1 suspended: Deerhurst; 1 closed: Sandhurst Horn's Ditch).
  Bewdley is station 2001 with 15-minute stage (mASD) and flow (m3/s).
- EA flood areas: 64 with `riverOrSea=River Severn` exactly; 3 more
  non-tidal areas list `River Severn, ...`; 18 list `Severn Estuary`
  (tidal, out of scope). Warnings in force that day: none on the Severn.
- EA Hydrology: all five reach stations have daily mean/max/min flow
  and daily max/min level plus 15-minute series, and cross-reference
  their NRFA ids (54005, 54095, 54001, 54032, 54057).
- NRFA thresholds (m3/s): Montford bankfull 220 / QMED 304.525 /
  Q05 153; Buildwas 285 / 380.733 / 208.9; Bewdley 420 / 341.471 /
  207; Saxons Lode 340 / not published / 298; Haw Bridge 460 / 495 / 387.

Small permitted EA samples are in `data/sample/` (see its README);
NRFA sample values stay in `data/cache/` and are summarised by count
only in the sample manifest.
