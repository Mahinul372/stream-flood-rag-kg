# An End-to-End Streaming Data Engineering and Hybrid Graph-RAG Framework for Evidence-Grounded River Flood Intelligence

**Study area:** River Severn, England — non-tidal reach from Montford
to Haw Bridge (the tidal Gloucester-Sharpness reach is excluded from
prediction). Default station: Bewdley.

A streaming data-engineering and evidence-grounded retrieval system
for Severn flood intelligence: Environment Agency (EA) river and
rainfall observations and flood warnings, National River Flow Archive
(NRFA) flow thresholds and catchment rainfall, a Kafka →
PostgreSQL/PostGIS/pgvector warehouse with dbt transformations, a
Neo4j knowledge graph, next-water-day bankfull/QMED exceedance
prediction, Hybrid Graph-RAG over flood-warning/report evidence, and
a Streamlit dashboard.

## Audited data foundations

Full detail in [`DATA_AUDIT.md`](DATA_AUDIT.md); access and licence
rules in [`docs/DATA_ACCESS_AND_LICENCES.md`](docs/DATA_ACCESS_AND_LICENCES.md);
machine-readable inventory in
[`data_source_inventory.csv`](data_source_inventory.csv).

- **EA real-time flood monitoring (Open Government Licence):** 22
  Severn stations listed, 20 active; Bewdley station reference 2001;
  64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary).
- **EA Hydrology archive (OGL):** Bewdley flow record 1921–2026 and
  level record 1970–2026, giving a century-scale training/replay
  archive at the default station.
- **NRFA thresholds (raw data redistribution restricted):** Bewdley
  bankfull 420 m³/s, QMED 341.471 m³/s, Q05 207 m³/s; Haw Bridge
  bankfull 460 m³/s. Raw NRFA files stay in the gitignored local
  cache; only derived thresholds are published, with citation.
- **EA Historic Flood Warnings 2006–2026 (OGL):** warning evidence
  corpus across the 64 Severn flood areas (exact riverOrSea=River Severn) for the graph/RAG layer.
- **Rainfall:** EA rain gauges plus NRFA catchment rainfall are the
  primary sources. NASA GPM IMERG is an optional ablation input only
  and is not yet validated for the Severn.

## Prediction task

Next-water-day exceedance of the bankfull and QMED flow thresholds at
non-tidal Severn stations (Montford to Haw Bridge), using only
information available by issue time. Historical replay is always
labelled as replay and never as live data.

**Prediction results (real data, 2026-12-20):** 51,138 derived rows,
label days 1990-10-01 to 2025-06-29; chronological split train
<2015-10-01, validation 2015-2019, test >=2019-10-01, 14-day event
embargo. Test positives: primary 229, bankfull 216, QMED 94, Q05 653.
Test pooled average precision (ML logistic / persistence / upstream):
primary 0.868/0.812/0.673, bankfull 0.875/0.780/0.558, QMED
0.740/0.670/0.701, Q05 0.906/0.919/0.909 (ML does not beat
persistence on Q05). QMED validation had zero positives, so its
threshold is a fixed 0.5 fallback. See `results/prediction/`.

**RAG results (2026-12-20):** 21-document official corpus manifest,
64-node/120-edge graph seed, 28-question verified benchmark
(5 multi-hop, 2 insufficient-evidence), top-k=5, extractive cited
answers. Answer accuracy: vector 0.536, vector+SQL 0.750,
vector+graph 0.714, full hybrid 0.857; hybrid recall 0.839,
multi-hop 0.600. Both insufficient-evidence questions fail in all
configurations. See `results/rag/`.

## Architecture

```
EA real-time monitoring ─┐
EA Hydrology archive ────┤
EA rain gauges ──────────┤
NRFA thresholds/catchment┤  (derived values only; raw stays cached)
EA Historic Flood Warn. ─┤
IMERG (optional ablation)┘
        │  Python source adapters (common event envelope)
        ▼
Kafka topics: river_observations / rainfall_observations /
              flood_reports / dead_letter
        ▼
PostgreSQL + PostGIS + pgvector warehouse (bronze → silver → gold, dbt)
        ├── Neo4j knowledge graph (stations, flood areas, warnings, evidence)
        ├── Prediction: next-water-day bankfull/QMED exceedance
        ├── Hybrid Graph-RAG: vector + SQL + graph evidence, cited answers
        └── Streamlit dashboard (Severn defaults, freshness-honest)
```

Design detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
Warehouse design: [`warehouse/README.md`](warehouse/README.md).
Dashboard: [`dashboard/README.md`](dashboard/README.md).
Progress and report: [`PROGRESS.md`](PROGRESS.md),
[`REPORT.md`](REPORT.md).

## Verification status

- Unit/contract tests cover the event envelope, streaming
  producer/consumer fakes, warehouse/dashboard/deployment static
  artifacts and monitoring helpers.
- **Service integration is unverified:** Docker is unavailable in the
  VM, so Kafka, PostgreSQL/PostGIS/pgvector, dbt, Neo4j and
  Streamlit have not been run together there. `docker-compose.yml`
  is statically validated only; a clean run on a Docker-capable
  machine is required before any deployment claim.
- No synthetic demo data is presented as observations anywhere;
  synthetic fixtures exist only in unit tests, labelled as such.

## Running locally

```bash
cp .env.example .env   # fill local secrets; never commit .env
docker compose up      # Docker-capable machine required
streamlit run dashboard/app.py
python3 scripts/validate_phase1.py
python3 scripts/validate_static.py
python3 -m unittest discover -s tests/unit
```

## Scope boundaries

River Severn only; river flow/level observations, rainfall, flood
warnings/reports, one prediction task family (next-water-day
bankfull/QMED exceedance) and evidence-grounded question answering
over that corpus. Tidal-reach prediction, other rivers and other
hazard types are out of scope.
