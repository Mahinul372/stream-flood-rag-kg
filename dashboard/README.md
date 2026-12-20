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
Service integration (Kafka/PostgreSQL/PostGIS/pgvector/dbt/Neo4j/
Streamlit/Docker) is unverified: Docker is unavailable in the VM, so
the Compose stack is statically validated only.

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
- `build_prediction_view` — next-water-day bankfull/QMED exceedance;
  while gated (default, until evaluated results are supplied) any
  probability is discarded.
- `build_graph_evidence_view` / `build_rag_evidence_view` — uncited
  answers are suppressed as `insufficient_evidence`.
- `default_access_blockers` — audit-recorded data-access and
  verification status (not live probe results).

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

Verified 2026-12-20 in the authoring VM: 16/16 checks pass
(Streamlit 1.68.0, pandas 2.3.3, Python 3.12.3). This is dashboard
rendering evidence only — Kafka/PostgreSQL/Neo4j/Docker integration
remains unverified; see `../docs/DOCKER_INTEGRATION_RUNBOOK.md`.

Tests: `tests/unit/test_dashboard_state.py` (pure helpers) and
`tests/unit/test_dashboard_apptest.py` (AppTest smoke; skipped when
Streamlit is not installed).
