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
evidence corpus. Rainfall features come from EA gauges and NRFA
catchment series; IMERG is an optional ablation input, not yet
validated. The prediction task is next-water-day bankfull/QMED
exceedance. Full-stack service integration is unverified because
Docker is unavailable in the VM.

## Data foundations

| Source | Audited coverage | Licence / restriction | Role |
|---|---|---|---|
| EA real-time flood monitoring | 22 Severn stations, 20 active; Bewdley ref 2001; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary) | OGL, attribution | Live/delayed observations, warning state |
| EA Hydrology archive | Bewdley flow 1921–2026; level 1970–2026 | OGL, attribution | Training/evaluation history, replay |
| NRFA thresholds | Bewdley bankfull 420, QMED 341.471, Q05 207 m³/s; Haw Bridge bankfull 460 m³/s | Raw redistribution restricted | Dated label thresholds (`threshold_history`) |
| NRFA catchment rainfall | Catchment series for Severn gauges | Raw redistribution restricted | Antecedent rainfall features |
| EA rain gauges | Gauge accumulations | OGL, attribution | Antecedent rainfall features |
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
  retry, deduplication and dead-letter quarantine. In-memory fakes
  are unit-tested; broker integration is unverified.
- **Warehouse:** PostgreSQL + PostGIS + pgvector, bronze/silver/gold
  with dbt models and singular tests. Thresholds are dated history;
  missing stays NULL; gold feature views enforce rainfall
  availability and next-water-day label rules; tidal stations are
  flagged out of prediction scope.
- **Knowledge graph + RAG:** Neo4j graph over stations, flood areas,
  warnings/reports and thresholds; vector/SQL/graph/Hybrid Graph-RAG
  configurations over citation-carrying chunks; uncited answers are
  suppressed.
- **Dashboard:** Streamlit, Severn defaults (Bewdley; Montford to Haw
  Bridge), flow vs bankfull/QMED/Q05 table, freshness-honest empty
  state, no synthetic demo data.
- **Deployment:** Docker Compose (Kafka KRaft, PostgreSQL/PostGIS/
  pgvector, Neo4j, dashboard; profile-gated workers), statically
  validated only.

## Prediction results

**Prediction results (real data, 2026-12-20):** 51,138 derived rows,
label days 1990-10-01 to 2025-06-29; chronological split train
<2015-10-01, validation 2015-2019, test >=2019-10-01, 14-day event
embargo. Test positives: primary 229, bankfull 216, QMED 94, Q05 653.
Test pooled average precision (ML logistic / persistence / upstream):
primary 0.868/0.812/0.673, bankfull 0.875/0.780/0.558, QMED
0.740/0.670/0.701, Q05 0.906/0.919/0.909 (ML does not beat
persistence on Q05). QMED validation had zero positives, so its
threshold is a fixed 0.5 fallback. See `results/prediction/`.

## RAG results

**RAG results (2026-12-20):** 21-document official corpus manifest,
64-node/120-edge graph seed, 28-question verified benchmark
(5 multi-hop, 2 insufficient-evidence), top-k=5, extractive cited
answers. Answer accuracy: vector 0.536, vector+SQL 0.750,
vector+graph 0.714, full hybrid 0.857; hybrid recall 0.839,
multi-hop 0.600. Both insufficient-evidence questions fail in all
configurations. See `results/rag/`.

## Verification

- Unit/contract tests: events, streaming, monitoring, dashboard
  state/view models, warehouse static artifacts, deployment static
  artifacts, cross-component contracts, Phase 1 artifacts.
- Static validators: `scripts/validate_phase1.py`,
  `scripts/validate_static.py`.
- **Unverified:** Docker builds, Compose service integration, Kafka
  broker behaviour, PostgreSQL migration/dbt execution, Neo4j load,
  Streamlit serving against live data. Docker is unavailable in the
  VM; these need a Docker-capable machine and recorded results.

## Limitations

- Thresholds are audited here for Bewdley (bankfull/QMED/Q05) and Haw
  Bridge (bankfull); other stations need checked NRFA records before
  labelling.
- Raw NRFA data cannot be redistributed, so exact reproduction from
  this repository alone is limited to derived values plus citations;
  raw inputs must be re-obtained from NRFA under its terms.
- IMERG has not been validated as a Severn rainfall feature source.
- Water-day definition/timezone must be recorded per source at
  ingest before labels are treated as final.
- Prediction excludes the tidal Gloucester-Sharpness reach by design.
