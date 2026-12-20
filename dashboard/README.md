# Dashboard

Streamlit dashboard for the Jamuna River Basin flood-intelligence
prototype, plus pure (Streamlit-free) state/view-model helpers.

## Honest default state

Source access is gated (see `../DATA_AUDIT.md`): FFWC/BWDB developer
documentation is registration-gated, NASA GPM IMERG numeric download
requires Earthdata Login + GES DISC authorization, and ReliefWeb
requires a pre-approved API `appname`. The dashboard therefore starts in
an explicitly empty/blocked state:

- no station rows, rainfall value, prediction probability, graph
  relationships, or RAG answer are shown;
- the Phase 1 access blockers are listed as audit findings, not as live
  probe results;
- there is **no synthetic demo mode and no demo data** in this app.
  Synthetic fixtures exist only in unit tests, labelled as such.

## Freshness rules (`state.py`)

`classify_freshness(mode, observed_at, ingested_at, now=..., thresholds=...)`
returns one of `live`, `delayed`, `historical_replay`, `synthetic_test`,
or `no_data`:

- Historical replay is **never** live, however recent the timestamp.
- Synthetic/unit-test data is **never** live.
- `live` requires declared live mode, timezone-aware observation *and*
  ingestion timestamps, and ages within configurable thresholds
  (`FreshnessThresholds`; env overrides
  `DASHBOARD_LIVE_MAX_AGE_SECONDS`,
  `DASHBOARD_LIVE_MAX_INGESTION_LAG_SECONDS`,
  `DASHBOARD_MAX_CLOCK_SKEW_SECONDS`). Default thresholds are local
  configuration placeholders, not verified FFWC cadence facts.
- Naive timestamps are rejected: the FFWC timezone is unverified, so
  assuming one would fabricate alignment.
- Unknown/missing provenance can never be live.

## View models (`view_models.py`)

Pure builders for station danger-level comparison (missing levels stay
missing, never zero; datum mismatches refuse comparison), rainfall
availability, prediction availability (probability suppressed while the
prediction experiment is gated), knowledge-graph relationships, RAG
evidence/citations (uncited answers are suppressed as
`insufficient_evidence`), and access blockers. Overall dashboard
freshness is the least-live claim among station feeds, so a replay feed
cannot hide behind a live banner.

## Run

Streamlit is lazy-imported, so `dashboard.app` imports without it;
`python -m dashboard.app` then exits with install instructions instead
of pretending to serve data.

```bash
pip install -r requirements.txt   # on a suitable machine
streamlit run dashboard/app.py
```

Streamlit was not installed in the audit VM, so the rendered UI has not
been executed there; the pure helpers are unit-tested
(`tests/unit/test_dashboard_state.py`).
