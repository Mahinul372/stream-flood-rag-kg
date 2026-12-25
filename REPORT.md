# Report — River Severn Flood Intelligence

**Study area:** River Severn, England — non-tidal Montford to Haw
Bridge; tidal Gloucester-Sharpness excluded from prediction.
**Default station:** Bewdley (EA station reference 2001).
**Date:** 2026-12-20.

## Summary

An end-to-end streaming data-engineering and Hybrid Graph-RAG system
for evidence-grounded Severn flood intelligence, built on audited
open data: EA real-time flood monitoring (22 stations, 20 active; 64
flood areas (exact riverOrSea=River Severn); Open Government Licence), the EA Hydrology archive
(Bewdley flow 1921–2026, level 1970–2026; OGL), NRFA flow thresholds
and catchment rainfall (derived values only; raw redistribution
restricted), and EA Historic Flood Warnings 2006–2026 (OGL) as the
evidence corpus. Rainfall from EA gauges and NRFA catchment series is
ingested and stored, but is **not yet used by the prediction model**
(flow/level, upstream, seasonality and station features only); IMERG
is an optional ablation input, not yet validated. The prediction task is next-water-day bankfull/QMED
exceedance, with live serving from a JSON logistic artifact. The
full stack ran together on 2026-12-20 via Podman + Apache Kafka in
the development environment, and exact Docker Engine container/bridge
execution plus the repo Postgres Dockerfile build passed in
GitHub Actions run #1 on 2026-12-21 (https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962;
ACCEPTANCE.md).

## Data foundations

| Source | Audited coverage | Licence / restriction | Role |
|---|---|---|---|
| EA real-time flood monitoring | 22 Severn stations, 20 active; Bewdley ref 2001; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary) | OGL, attribution | Live/delayed observations, warning state |
| EA Hydrology archive | Bewdley flow 1921–2026; level 1970–2026 | OGL, attribution | Training/evaluation history, replay |
| NRFA thresholds | Bewdley bankfull 420, QMED 341.471, Q05 207 m³/s; Haw Bridge bankfull 460 m³/s | Raw redistribution restricted | Dated label thresholds (`threshold_history`) |
| NRFA catchment rainfall | Catchment series for Severn gauges | Raw redistribution restricted | Ingested/stored; not yet a model feature |
| EA rain gauges | Gauge accumulations | OGL, attribution | Ingested/stored; not yet a model feature |
| EA Historic Flood Warnings | 2006–2026, 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary) | OGL, attribution | Graph/RAG evidence corpus |
| NASA GPM IMERG | Satellite rainfall | Open with citation; Earthdata access | Optional ablation only, not yet validated |

Binding rules: `docs/DATA_ACCESS_AND_LICENCES.md`. Machine-readable
inventory: `data_source_inventory.csv`. Audit detail:
`DATA_AUDIT.md`.

## System design

- **Contracts (`common/`):** one event envelope for river, rainfall
  and flood-warning/report events; observed/published/ingested
  timestamps kept distinct; deterministic event IDs; replay never
  labelled live; river payloads carry flow (m³/s) and/or level (m
  with datum), bankfull/QMED/Q05 thresholds and the source water-day
  label.
- **Streaming:** Kafka topics `river_observations`,
  `rainfall_observations`, `flood_reports`, `dead_letter`, with
  retry, deduplication and dead-letter quarantine. Verified
  2026-12-20 end-to-end on Apache Kafka 3.9.0: duplicate counted once,
  malformed probe dead-lettered, integration smoke failures [].
- **Warehouse:** PostgreSQL + PostGIS + pgvector, bronze/silver/gold
  with dbt models and singular tests. Thresholds are dated history;
  missing stays NULL; gold feature views enforce
  next-water-day label rules; tidal stations are
  flagged out of prediction scope.
- **Knowledge graph + RAG:** Neo4j graph over stations, flood areas,
  warnings/reports and thresholds; vector/SQL/graph/Hybrid Graph-RAG
  configurations over citation-carrying chunks; uncited answers are
  suppressed.
- **Dashboard:** Streamlit, Severn defaults (Bewdley; Montford to Haw
  Bridge), flow vs bankfull/QMED/Q05 table from Postgres, Neo4j
  relationships, Hybrid Graph-RAG question box, live prediction
  panel (calibrated probability, threshold, model version, data
  freshness, insufficient-data state), offline results labelled
  offline, no synthetic demo data.
- **Deployment:** Docker Compose (Kafka KRaft, PostgreSQL/PostGIS/
  pgvector, Neo4j, dashboard; profile-gated real workers + dbt).
  Ran end to end with Apache Kafka;
  exact Docker Engine container/bridge run passed in GitHub
  Actions run #1 (https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962).

## Prediction results

**Prediction results (real data, 2026-12-20):** 51,138 derived rows,
label days 1990-10-01 to 2025-06-29; chronological split train
<2015-10-01, validation 2015-2019, test >=2019-10-01, 14-day event
embargo. Test positives: primary 229, bankfull 216, QMED 94, Q05 653.
Test pooled average precision (gradient boosting / logistic /
persistence / upstream): primary 0.987/0.960/0.812/0.673, bankfull
0.986/0.966/0.780/0.558, QMED 0.981/0.941/0.670/0.701, Q05
0.965/0.934/0.919/0.909. Correction: the previously reported logistic
primary AP 0.868 was an unconverged-solver artefact; the converged
logistic model gives 0.960 (see `results/prediction/README.md`).
Primary calibration on test: gradient boosting Brier 0.0034, ECE
0.0026; logistic raw Brier 0.0171, ECE 0.0236, improved by
validation-fit Platt scaling to Brier 0.0060, ECE 0.0032.
Event-blocked primary test: gradient boosting detects 16/16 events,
logistic and persistence 15/16. Station-held-out ranking transfers
(primary AP within 0.03 of pooled) but operating thresholds do not
(Saxons Lode/Haw Bridge logistic recall 0.278/0.311), and QMED at
held Haw Bridge collapses (gradient boosting AP 0.068, below
persistence 0.905). QMED validation had zero positives, so its
threshold is a fixed 0.5 fallback. See `results/prediction/`.

## RAG results

**RAG results (2026-12-20):** 21-document official corpus manifest,
45 evidence chunks, 79 structured facts, 112-node/227-edge graph
seed, 40-question verified benchmark (9 multi-hop,
8 insufficient-evidence), top-k=5, extractive cited answers.
Key-phrase coverage (BM25; extractive excerpts, no language model): vector 0.650, vector+SQL
0.750, vector+graph 0.850, full hybrid 0.950; multi-hop 0.778.
Citation correctness for the full hybrid is 0.410. The benchmark uses
in-memory retrieval and does not test Neo4j/pgvector serving.
Hand-written grounding rules refuse 8 of 8 insufficient-evidence
questions, but were refined against this same benchmark, so that is
not an independent generalisation test. Semantic
MiniLM embeddings (fastembed ONNX, 384-d) are integrated, the
pgvector index is rebuilt semantic (45/45 chunks), and the same
benchmark gives 0.625/0.775/0.800/0.900 — honestly worse in the
hybrid merge, so BM25 remains the default vector model. Historic Flood Warnings aggregates (July
2026 edition, OGL) cover 1,368 messages across 59 of the 64 current
River Severn flood-area codes; rows are messages, not events.
See `results/rag/` and `corpus/`.

## Verification

- Unit/contract tests: events, streaming, monitoring, dashboard
  state/view models, warehouse static artifacts, deployment static
  artifacts, cross-component contracts, Phase 1 artifacts.
- Static validators: `scripts/validate_phase1.py`,
  `scripts/validate_static.py`.
- Dashboard rendering verified headlessly (`scripts/smoke_dashboard.py`).
- **Live-stack evidence 2026-12-20:** ingestion sent river 6 /
  rainfall 1 / malformed probe 1; consumer received 8, inserted 6,
  duplicates 1 (first run; the later Apache Kafka rerun inserted 5
  with 2 duplicates because one event was already stored), dead-lettered 1; migrations 001–007; dbt
  PASS=108; Neo4j 112 nodes / 227 edges; pgvector 45 evidence
  chunks; dashboard health ok. See runbook + ACCEPTANCE.md.
- **Exact Docker verified:** container/bridge execution and repo
  Postgres Dockerfile build passed in GitHub Actions run #1
  (https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962). IMERG
  remains an unvalidated optional ablation, not a completion-bar
  item under the Severn adaptation.

## Limitations

- Prediction thresholds do not transfer across stations without
  station-local validation, and QMED does not transfer to a held-out
  downstream station (see station-held-out results).
- Raw NRFA data cannot be redistributed, so exact reproduction from
  this repository alone is limited to derived values plus citations;
  raw inputs must be re-obtained from NRFA under its terms.
- IMERG has not been validated as a Severn rainfall feature source.
- Water-day definition/timezone must be recorded per source at
  ingest before labels are treated as final.
- Prediction excludes the tidal Gloucester-Sharpness reach by design.
