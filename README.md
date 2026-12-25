# An End-to-End Streaming Data Engineering and Hybrid Graph-RAG Framework for Evidence-Grounded River Flood Intelligence

This project demonstrates how modern **data engineering and artificial
intelligence work together as one system**: live environmental data is
ingested, validated, streamed, modelled and stored through a production-style
data pipeline, and that engineered data foundation then powers two AI
capabilities — machine-learning flood prediction and evidence-grounded
question answering with Hybrid Graph-RAG. It is a complete, working
implementation, not a notebook experiment: Apache Kafka streaming, a
PostgreSQL/PostGIS/pgvector warehouse transformed with dbt, a Neo4j
knowledge graph, evaluated prediction models with live serving, a
four-configuration RAG evaluation, a Streamlit dashboard, automated tests,
and a Docker Compose deployment verified end to end in CI.

The connection between the two disciplines is the point of the design.
Data engineering provides what AI systems need to be trustworthy —
provenance, data contracts, deduplication, leakage-safe features,
chronological evaluation and reproducible deployment — while AI turns the
resulting data products into decisions: next-water-day flood-threshold
exceedance probabilities (test average precision **0.987**; **0.882** on
days starting below threshold) and cited, refusal-aware evidence
retrieval (full-hybrid key-phrase coverage **0.950**, citation
correctness **0.410**).

## Why this dataset

The River Severn, England, was chosen because its data is **publicly
available and complete for every layer this system requires** — a rare
combination. The Environment Agency publishes, under the Open Government
Licence and without API keys, 15-minute river level/flow observations,
rainfall gauges, current flood warnings, 64 delineated flood areas, a
century-scale hydrology archive (Bewdley flow from 1921) and historic flood
warnings from 2006. The UK National River Flow Archive adds the published
bankfull/QMED flow thresholds and catchment rainfall needed for
physically meaningful prediction labels. Together these sources supply
streaming inputs, long training history, geospatial structure, warning
evidence and ground-truth thresholds in one coherent basin — so the full
pipeline could be built and evaluated on real, official data with no
fabricated records, endpoints or results. The study reach is the non-tidal
Severn from Montford to Haw Bridge (default station: Bewdley); the tidal
Gloucester-Sharpness reach is excluded from prediction.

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

**Leakage control:** chronological split (train <2015-10-01,
validation 2015–2019, test ≥2019-10-01) with a 14-day embargo;
features use only complete water days available by the 09:00 UTC issue
time and thresholds are chosen on validation only. The model uses
flow/level, upstream, seasonality and station features only; rainfall
is ingested and stored but is not yet a model feature. Because AP 0.987 includes days
already above threshold, the harder subset starting below threshold
(6,261 test days, 46 positives) gives AP gradient boosting **0.882**,
logistic 0.792, persistence 0.247 (`scripts/below_threshold_ap.py`,
`results/prediction/below_threshold_ap.csv`).

**RAG results (2026-12-20):** 21-document official corpus manifest,
45 evidence chunks, 79 structured facts, 112-node/227-edge graph
seed, 40-question verified benchmark (9 multi-hop,
8 insufficient-evidence), top-k=5, extractive cited answers.
No language model writes answers: the system returns up to five cited
excerpts, scored by **key-phrase coverage** — whether the expected key
phrases appear anywhere in them. BM25 coverage: vector 0.650,
vector+SQL 0.750, vector+graph 0.850, full hybrid **0.950**, with
citation correctness **0.410** and multi-hop 0.778. The benchmark runs
**in-memory retrieval** over the corpus/graph seed; it does not test
the Neo4j or pgvector serving path. Hand-written grounding rules
refuse 8 of 8 insufficient-evidence questions, but those rules were
refined against this same benchmark, so 8/8 is not an independent
generalisation test. Semantic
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
Evaluation report: [`REPORT.md`](REPORT.md).

## Verification status

Full acceptance audit: [`ACCEPTANCE.md`](ACCEPTANCE.md).
Demo: [`docs/DEMO.md`](docs/DEMO.md).

- **End-to-end stack verified:** EA live ingestion → Apache Kafka 3.9.0
  topics → consumer (duplicate + malformed handling proven) →
  PostgreSQL/PostGIS/pgvector warehouse (migrations 001–007; dbt
  `PASS=108`) → Neo4j 5.26 (112 nodes / 227 edges) → dashboard health
  `ok` with a live prediction panel; integration smoke failures [].
- **Exact Docker verification:** Docker Engine container/bridge
  execution and the repository Postgres Dockerfile build passed in
  GitHub Actions (3m 56s):
  https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962
- **Live prediction serving:** JSON logistic artifact
  (`severn-primary-logistic-1.0.0`), EA real-time feature builder
  with availability timestamps and leakage guard, calibrated
  probability + threshold + freshness in the dashboard, and an
  explicit insufficient-data state instead of fabricated inputs.
- **Tests:** 228 unit tests + 26 subtests, 4 live-stack integration
  tests, static validators and dashboard smoke tests pass.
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
metrics/figures, `docs/` architecture/demo/licences, `tests/` unit +
env-gated integration tests.

Troubleshooting: if Compose fails on `${POSTGRES_PASSWORD:?}` /
`${NEO4J_PASSWORD:?}`, fill `.env` locally. If the dashboard shows
the empty state, the warehouse has no rows yet — run ingestion,
consumer and dbt from `docs/DEMO.md`. If Kafka topics are missing,
create them as in the demo, then use
`scripts/integration_smoke.py` to verify the stack.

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
