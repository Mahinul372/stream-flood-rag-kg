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

**RAG results (2026-12-20):** 21-document official corpus manifest,
45 evidence chunks, 79 structured facts, 112-node/227-edge graph
seed, 40-question verified benchmark (9 multi-hop,
8 insufficient-evidence), top-k=5, extractive cited answers.
Answer accuracy (BM25 vector model): vector 0.650, vector+SQL
0.750, vector+graph 0.850, full hybrid 0.950; multi-hop 0.778.
A generic asked-attribute grounding gate refuses 8 of 8
insufficient-evidence questions in every configuration. Semantic
MiniLM embeddings (fastembed ONNX, 384-d) are integrated, the
pgvector index is rebuilt semantic (45/45 chunks), and the same
benchmark gives 0.625/0.775/0.800/0.900 — honestly worse in the
hybrid merge, so BM25 remains the default vector model. Historic Flood Warnings aggregates (July
2026 edition, OGL) cover 1,368 messages across 59 of the 64 current
River Severn flood-area codes; rows are messages, not events.
See `results/rag/` and `corpus/`.

## Architecture

![Architecture diagram](docs/architecture.svg)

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

## Verification status (2026-12-20)

Full acceptance audit: [`ACCEPTANCE.md`](ACCEPTANCE.md). Evidence
record: [`docs/DOCKER_INTEGRATION_RUNBOOK.md`](docs/DOCKER_INTEGRATION_RUNBOOK.md).
Demo: [`docs/DEMO.md`](docs/DEMO.md).

- **End-to-end stack ran together** in the authoring VM via Podman +
  podman-compose with **Apache Kafka 3.9.0** (the earlier "OOM" was
  sandbox IPv6 TCP interception, fixed by an IPv4-stack override):
  EA live ingestion → Kafka topics → consumer (duplicate +
  malformed handling proven) → PostgreSQL 16.4/PostGIS 3.4.3/
  pgvector 1.0.0 (migrations 001–007; dbt `PASS=108`) → Neo4j
  5.26.35 (112 nodes / 227 edges) → dashboard health `ok` with a
  live prediction panel; integration smoke failures [].
- **Live prediction serving:** JSON logistic artifact
  (`severn-primary-logistic-1.0.0`), EA real-time feature builder
  with availability timestamps and leakage guard, calibrated
  probability + threshold + freshness in the dashboard, and an
  explicit insufficient-data state instead of fabricated inputs.
- **Sandbox deviation, stated plainly:** host networking (bridge
  netns blocked) and a sandbox-equivalent Postgres image. Docker
  Engine's daemon runs in the VM but container/bridge execution is
  blocked by the sandbox (setns/netlink EPERM); exact Docker +
  bridge + repo Postgres Dockerfile build remain **incomplete**,
  so the project is not called done (ACCEPTANCE.md).
- No synthetic demo data is presented as observations anywhere;
  synthetic fixtures exist only in unit tests, labelled as such.

## Running locally

Prerequisites: Docker Engine + Compose v2 (normal route), ~4 GB RAM.
Ports (127.0.0.1): dashboard 8501, PostgreSQL 5432, Neo4j HTTP 7474 /
Bolt 7687, Kafka 9092.

```bash
cp .env.example .env   # fill local secrets; never commit .env
docker compose build
docker compose up -d
# create topics, run workers/dbt/pgvector/smoke: see docs/DEMO.md
python3 scripts/validate_phase1.py
python3 scripts/validate_static.py
python3 -m unittest discover -s tests/unit
```

Repository map: `common/` event contracts, `ingestion/` EA/NRFA
adapters, `workers/` Kafka ingestion/consumer, `streaming/` topics
and fakes, `warehouse/` migrations + dbt, `knowledge_graph/` seed +
Cypher, `corpus/` evidence, `rag/` retrieval/benchmark,
`prediction/` evaluation, `dashboard/` Streamlit app, `results/`
metrics/figures, `docs/` architecture/demo/runbook, `tests/` unit +
env-gated integration tests.

Troubleshooting: if Compose fails on `${POSTGRES_PASSWORD:?}` /
`${NEO4J_PASSWORD:?}`, fill `.env` locally. If the dashboard shows
the empty state, the warehouse has no rows yet — run ingestion,
consumer and dbt from `docs/DEMO.md`. If Kafka topics are missing,
create them as in the demo. In the restricted sandbox, container
healthchecks can report `unhealthy` while external probes pass;
use `scripts/integration_smoke.py` as evidence there.

Licence: GPLv3 (`LICENSE`). EA data is Open Government Licence;
this uses Environment Agency flood and river level data from the
real-time data API (Beta). Data from the UK National River Flow
Archive (derived thresholds only; raw NRFA data is not redistributed).

## Scope boundaries

River Severn only; river flow/level observations, rainfall, flood
warnings/reports, one prediction task family (next-water-day
bankfull/QMED exceedance) and evidence-grounded question answering
over that corpus. Tidal-reach prediction, other rivers and other
hazard types are out of scope.
