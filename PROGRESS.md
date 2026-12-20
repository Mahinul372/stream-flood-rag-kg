# Progress — River Severn Flood Intelligence

**Study area:** River Severn, England — non-tidal Montford to Haw
Bridge; tidal Gloucester-Sharpness excluded from prediction.
**Default station:** Bewdley (EA station reference 2001).
**Last recorded:** 2026-12-20.

## Status summary

Data audit complete with a **go** decision: EA real-time monitoring
(22 Severn stations, 20 active; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary)) and the EA Hydrology
archive (Bewdley flow 1921–2026, level 1970–2026) are Open Government
Licence; NRFA thresholds (Bewdley bankfull 420 m³/s, QMED
341.471 m³/s, Q05 207 m³/s; Haw Bridge bankfull 460 m³/s) are
available as derived values with raw redistribution restricted; EA
Historic Flood Warnings 2006–2026 (OGL) form the evidence corpus;
EA gauges + NRFA catchment rainfall are the primary rainfall sources
and IMERG is an optional, not-yet-validated ablation.

Prediction task: next-water-day bankfull/QMED exceedance.
Full stack ran together 2026-12-20 via Podman in the authoring VM
with documented sandbox deviations; exact Docker/Apache-Kafka
deployment remains incomplete, so the project is not called done
(ACCEPTANCE.md).

## Workstreams

| Workstream | State | Notes |
|---|---|---|
| Data audit + inventory + licences | Complete | `DATA_AUDIT.md`, `data_source_inventory.csv`, `docs/DATA_ACCESS_AND_LICENCES.md` |
| Event envelope + payload contracts | Complete | `common/` — flow/level, bankfull/QMED/Q05 thresholds, water day, flood-area fields |
| Streaming topics/producer/consumer | Complete + live-verified (sandbox) | Real workers; Kafka API topics river 7/rainfall 1/reports 0/dead_letter 1; duplicate + malformed handling proven |
| Warehouse migrations + dbt models | Complete + executed | Migrations 001–007; dbt PASS=108; PostGIS/pgvector verified |
| Dashboard | Complete + smoke-verified | Severn defaults, Bewdley default station; Streamlit AppTest + headless server health 16/16 (`scripts/smoke_dashboard.py --server`) |
| Monitoring helpers | Complete | Pure metrics/recovery checks; scenarios `not_run` |
| Deployment (Compose/Dockerfile/env) | Ran via Podman; exact Docker incomplete | Real profile-gated workers + dbt service; sandbox deviations in runbook |
| Ingestion adapters | Complete | EA real-time/Hydrology + NRFA adapters with provenance, quality fields, licence guard, replay labelling; bounded samples in `data/sample/` |
| Prediction experiment | Complete | 51,138 rows; primary test AP gradient boosting 0.987, logistic 0.960, persistence 0.812; calibration, operating points, event-blocked and station-held-out analyses in `results/prediction/` |
| Corpus + knowledge graph | Complete | 21 documents, 45 evidence chunks, 79 facts, 112-node/227-edge graph; Historic Flood Warnings July 2026 aggregates (1,368 Severn messages, 59/64 codes) |
| Hybrid Graph-RAG | Complete | 40-question benchmark (9 multi-hop, 8 insufficient-evidence); full hybrid accuracy 0.925, refusal 7/8; `results/rag/` |
| Full-stack integration run | Done in sandbox; Docker exact incomplete | Evidence in runbook; ACCEPTANCE.md verdicts |

## Verification recorded

- Unit/contract tests for events, streaming, monitoring, dashboard
  state/AppTest, warehouse static artifacts, deployment static
  artifacts, prediction analysis, RAG grounding, corpus/graph and
  cross-component contracts.
- `scripts/validate_phase1.py` — audit artifacts, inventory and
  audited Severn facts.
- `scripts/validate_static.py` — Python/YAML/Compose/env/requirements
  static checks and fabricated-claim/secret scans.
- `scripts/smoke_dashboard.py --server` — Streamlit rendering and
  headless server health (16/16 checks, 2026-12-20).
- Live-stack run 2026-12-20 recorded in
  `docs/DOCKER_INTEGRATION_RUNBOOK.md`; acceptance audit in
  `ACCEPTANCE.md`.
- Not verified: exact Docker Engine/bridge/Apache Kafka/repo
  Postgres Dockerfile build.

## Decisions

- **2026-12-20:** Study reach is the non-tidal Severn, Montford to
  Haw Bridge; tidal Gloucester-Sharpness stations are out of
  prediction scope.
- **2026-12-20:** Prediction is next-water-day bankfull/QMED
  exceedance with dated, label-grade thresholds only.
- **2026-12-20:** Raw NRFA data stays in the gitignored local cache;
  only derived thresholds/catchment values are stored/published, with
  citation.
- **2026-12-20:** IMERG is an optional ablation input, not a primary
  rainfall source, until validated for the Severn.
- **2026-12-20:** Historical replay is always labelled replay, never
  live; synthetic fixtures exist only in unit tests.

## Next steps

1. Re-run the Compose stack on a normal Docker machine (bridge
   networking, Apache Kafka, repo Postgres Dockerfile) and record
   results to close the last deployment-verification gap.
2. Validate IMERG as a rainfall ablation against EA gauges/NRFA
   catchment rainfall before any feature use.
3. Expand the RAG benchmark with independently authored questions and
   semantic retrieval; fix the remaining unsupported-attribute refusal
   case (severn-40) without hard-coding.
4. Add station-local threshold validation before any operational
   alerting use; QMED transfer to unseen stations is not supported.
