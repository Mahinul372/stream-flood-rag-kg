# Architecture — River Severn Flood Intelligence

Study scope: non-tidal River Severn, Montford to Haw Bridge, England.
The tidal Gloucester-Sharpness reach is excluded from prediction.
Default station: Bewdley (EA station reference 2001).

**Verification status:** the stack below ran together on
2026-12-20 via Podman in the authoring VM (host networking,
Redpanda Kafka API, sandbox-equivalent Postgres image). Exact
Docker/bridge/Apache-Kafka verification remains incomplete;
see `../ACCEPTANCE.md` and `architecture.svg`.

## Data flow

```mermaid
flowchart LR
    EA1[EA real-time flood monitoring<br/>22 stations, 20 active, 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary), OGL] --> P[Python source adapters]
    EA2[EA Hydrology archive<br/>Bewdley flow 1921-2026, level 1970-2026, OGL] --> P
    EA3[EA rain gauges, OGL] --> P
    NRFA[NRFA thresholds + catchment rainfall<br/>derived values only, raw restricted] --> P
    WARN[EA Historic Flood Warnings<br/>2006-2026, OGL] --> P
    IMERG[NASA GPM IMERG<br/>optional ablation, not yet validated] -.-> P
    P --> K[Kafka topics<br/>river_observations, rainfall_observations,<br/>flood_reports, dead_letter]
    K --> W[(PostgreSQL + PostGIS + pgvector<br/>bronze / silver / gold via dbt)]
    W --> G[Neo4j knowledge graph]
    W --> PRED[Prediction<br/>next-water-day bankfull/QMED exceedance]
    W --> RAG[Hybrid Graph-RAG<br/>vector + SQL + graph, cited answers]
    G --> RAG
    W --> D[Streamlit dashboard<br/>Bewdley default, freshness-honest]
    PRED --> D
    RAG --> D
```

## Contracts

- **Event envelope (`common/events.py`):** deterministic `event_id`,
  distinct observed/published/ingested timestamps, `data_mode` in
  {live, delayed, historical_replay, synthetic_test}. Replay and
  synthetic data can never be labelled live.
- **River payload:** `station_id`, `flow_m3s` and/or `water_level_m`
  (with `datum`), optional `bankfull_flow_m3s` / `qmed_flow_m3s` /
  `q05_flow_m3s`, `water_day`, flood-area identity, tidal flag.
  Missing measurements are explicit, never zero.
- **Rainfall payload:** value, unit, product, run, gauge/catchment
  identity; accumulations carry their period.
- **Flood warning/report payload:** title, original organisation,
  original URL, publication timestamp, flood area and severity when
  the source provides them.

## Warehouse

Bronze keeps untouched payloads plus provenance and licence status.
Silver enforces station scope flags (`is_tidal`,
`in_prediction_scope`), dated `threshold_history` (bankfull/QMED/Q05,
m³/s), constrained observations and derived Severn relevance with
evidence. Gold provides latest-observation and feature-ready views
(rainfall `available_at` leakage guard, next-water-day labels),
water-day summaries, document chunks with pgvector embeddings,
prediction runs/predictions and RAG evaluation tables. Detail:
`warehouse/README.md`.

## Prediction

Next-water-day bankfull and QMED exceedance at non-tidal stations.
Features use only information available by issue time; labels come
from the following water day against the threshold in force;
evaluation is chronological and station-aware against
persistence/upstream baselines, with gradient boosting and
converged logistic regression. Primary test AP is 0.987
(gradient boosting) and 0.960 (logistic); see `REPORT.md`.

## Evidence layer

EA Historic Flood Warnings (2006–2026, OGL) and rights-cleared
Severn reports are chunked with citation metadata; the Neo4j graph
links stations, flood areas, warnings and thresholds from
provenanced records only. Vector, vector+SQL, vector+KG and Hybrid
Graph-RAG configurations are compared on one fixed question set;
uncited or weakly grounded answers are suppressed as
insufficient evidence. On the 40-question benchmark, full
hybrid accuracy is 0.925; see `REPORT.md`.

## Honesty rules

1. Historical replay is always labelled replay, never live.
2. Synthetic fixtures exist only in unit tests, labelled as such; no
   synthetic demo data in the dashboard.
3. Missing flow/level/rainfall stays missing, never zero; exceedance
   is unknown (NULL) when flow or threshold is missing.
4. Raw NRFA data stays in the gitignored local cache; only derived
   values with citation are stored or published.
5. IMERG is an optional ablation input until validated for the
   Severn; it is never a primary rainfall source here.
6. No exact-Docker deployment claim until the Compose stack has
   run on a normal Docker machine with recorded results; sandbox
   evidence is labelled with its deviations.
