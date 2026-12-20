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
Service integration is unverified (no Docker in the VM).

## Workstreams

| Workstream | State | Notes |
|---|---|---|
| Data audit + inventory + licences | Complete | `DATA_AUDIT.md`, `data_source_inventory.csv`, `docs/DATA_ACCESS_AND_LICENCES.md` |
| Event envelope + payload contracts | Complete | `common/` — flow/level, bankfull/QMED/Q05 thresholds, water day, flood-area fields |
| Streaming topics/producer/consumer | Complete (fakes) | In-memory implementations; Kafka service integration unverified |
| Warehouse migrations + dbt models | Complete (static) | `threshold_history` dated thresholds; not executed (no Docker/PostgreSQL in VM) |
| Dashboard | Complete (pure helpers + app) | Severn defaults, Bewdley default station, freshness-honest empty state |
| Monitoring helpers | Complete | Pure metrics/recovery checks; scenarios `not_run` |
| Deployment (Compose/Dockerfile/env) | Complete (static) | Statically validated; workers profile-gated placeholders |
| Ingestion adapters | In progress (parallel work) | EA/NRFA/warning adapters against the `common` contracts |
| Prediction experiment | Results pending | Placeholder in `REPORT.md`/`DATA_AUDIT.md` for coordinator-supplied metrics |
| Knowledge graph + Hybrid Graph-RAG | Results pending | Placeholder in `REPORT.md`/`DATA_AUDIT.md` for coordinator-supplied metrics |
| Full-stack integration run | Blocked on environment | Needs a Docker-capable machine; record results when run |

## Verification recorded

- Unit/contract tests for events, streaming, monitoring, dashboard,
  warehouse static artifacts, deployment static artifacts and
  cross-component contracts.
- `scripts/validate_phase1.py` — audit artifacts, inventory and
  audited Severn facts.
- `scripts/validate_static.py` — Python/YAML/Compose/env/requirements
  static checks and fabricated-claim/secret scans.
- Not verified: any live service, Docker build, dbt run, Kafka
  broker, PostgreSQL migration execution, Neo4j load, or Streamlit
  serving against real data.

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

1. Coordinator inserts prediction and RAG metrics at the marked
   placeholders once result records land.
2. Record per-station thresholds and water-day conventions at ingest
   for stations beyond Bewdley/Haw Bridge.
3. Run the full Compose stack on a Docker-capable machine and record
   integration results before any deployment claim.
