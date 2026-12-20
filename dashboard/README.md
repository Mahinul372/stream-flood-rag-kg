# Dashboard

Streamlit dashboard for the River Severn (England) flood-intelligence
prototype, plus pure (Streamlit-free) state/view-model helpers.

Study scope: the non-tidal Severn from Montford to Haw Bridge. The
tidal Gloucester-Sharpness reach is excluded from prediction. The
default station is Bewdley (EA station reference 2001; EA Hydrology
flow record 1921-2026, level record 1970-2026).

## Honest default state

The default state is empty: no station rows, rainfall value,
prediction probability, graph relationships, or RAG answer are shown
until real records are supplied. There is no synthetic demo mode and
no demo data; synthetic fixtures exist only in unit tests, labelled
as such.

Data-access status shown in the app comes from `../DATA_AUDIT.md` and
`../docs/DATA_ACCESS_AND_LICENCES.md`: EA real-time flood monitoring
(22 Severn stations, 20 active; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary)) and the EA Hydrology
archive are open under the Open Government Licence; NRFA thresholds
(Bewdley bankfull 420 m3/s, QMED 341.471 m3/s, Q05 207 m3/s; Haw
Bridge bankfull 460 m3/s) are derived values whose raw data must not
be redistributed; EA Historic Flood Warnings (2006-2026) are OGL;
IMERG rainfall is an optional, not-yet-validated ablation input.
Service integration ran 2026-12-20 via Podman in the authoring VM:
the dashboard read Postgres latest observations and Neo4j
relationships with health `ok`. Exact Docker verification remains
incomplete (../ACCEPTANCE.md).

## Freshness rules (`state.py`)

- Historical replay is never classified as live, however recent the
  replayed timestamp is. Synthetic data is never live.
- `live` requires an explicit live mode, timezone-aware observation
  and ingestion timestamps, and both ages within configurable
  thresholds (`DASHBOARD_LIVE_MAX_AGE_SECONDS`,
  `DASHBOARD_LIVE_MAX_INGESTION_LAG_SECONDS`,
  `DASHBOARD_MAX_CLOCK_SKEW_SECONDS`). Defaults are local
  configuration placeholders, not verified EA cadence facts.
- Naive timestamps are rejected rather than assumed to be in any
  timezone.
- Overall dashboard freshness is the least-live claim among station
  feeds, so one replay feed cannot hide behind a live banner.

## View models (`view_models.py`)

Pure builders; missing inputs stay `None`/`unknown`/`unavailable`
with an explicit reason:

- `build_station_threshold_view` — flow (m3/s) and water level (m)
  against bankfull/QMED/Q05 flow thresholds; status
  (`above_bankfull`/`at_bankfull`/`below_bankfull`/`unknown`) is
  defined only when flow and bankfull are both present.
- `build_rainfall_view` — EA gauge / NRFA catchment accumulation;
  IMERG labelled as optional ablation when supplied.
- `build_prediction_view` — next-water-day primary bankfull/QMED
  exceedance; gated when no serving source is configured, otherwise
  shows the calibrated probability with operating threshold, model
  version, source, feature/label water days and issue time, or an
  insufficient-data reason (offline evaluated results are shown
  labelled offline in the app).
- `build_graph_evidence_view` / `build_rag_evidence_view` — uncited
  answers are suppressed as `insufficient_evidence`.
- `default_access_blockers` — audit-recorded data-access and
  verification status (not live probe results).

## Prediction panel serving

The panel serves `../results/prediction/serving_model.json`
(`severn-primary-logistic-1.0.0`) from complete-water-day inputs
via `prediction/serving.py`. Source selection:
`PREDICTION_SERVING_SOURCE=warehouse|ea_realtime|ea_hydrology`;
by default the warehouse (`gold.station_daily_summary`) is used
when `POSTGRES_*` is configured and the panel is gated otherwise,
so no network fetch is sprung on the reader. EA sources fetch on
render (explicit opt-in; `PREDICTION_CACHE_DIR` enables the bounded
response cache, `PREDICTION_STATION` selects the station, default
Bewdley). Verified 2026-12-20: the warehouse daily summary was
empty and EA Hydrology daily-max lagged ~41 days, so both show
insufficient-data; EA real-time aggregation served Bewdley
(feature day 2026-12-19, label day 2026-12-20, calibrated
probability 1.7e-9 vs operating threshold 0.3727). Haw Bridge has
no EA real-time flow measure and is insufficient-data there.
Stale/missing core inputs always show insufficient-data with
reasons; a past label day is never presented as live.

## Run

```bash
streamlit run dashboard/app.py
```

Without Streamlit installed, `python -m dashboard.app --help` prints
usage and exits 0; a plain run exits 2 with instructions and shows no
data.

Headless smoke (AppTest rendering of the empty state, the committed
EA sample snapshot replayed as `historical_replay`, and labelled
synthetic branch coverage; `--server` also boots `streamlit run` and
polls `/_stcore/health`):

```bash
.venv/bin/python scripts/smoke_dashboard.py --server
```

Headless rendering smoke plus live-container health/data evidence
are recorded in `../docs/DOCKER_INTEGRATION_RUNBOOK.md`.

Tests: `tests/unit/test_dashboard_state.py` (pure helpers),
`tests/unit/test_dashboard_apptest.py` (AppTest smoke; skipped when
Streamlit is not installed) and
`tests/unit/test_prediction_serving.py` (artifact, feature parity,
leakage, insufficient-data).
