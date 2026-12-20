# An End-to-End Streaming Data Engineering and Hybrid Graph-RAG Framework for Evidence-Grounded River Flood Intelligence

**Research focus:** Bangladesh's Jamuna River Basin

**Central research question:** Does integrating streaming river observations, structured geospatial data, and knowledge-graph relationships improve the factual accuracy and evidence retrieval capabilities of AI-powered flood intelligence?

## Current status

Phase 1 data audit complete; the project has a **conditional go** for
architecture and source-agnostic implementation. This milestone adds tested
event/streaming contracts, warehouse and knowledge-graph artifacts,
prediction-evaluation logic, four-configuration RAG orchestration, dashboard
state handling, monitoring helpers, and Docker Compose deployment files.

It does **not** yet contain verified FFWC ingestion, downloaded NASA rainfall,
a ReliefWeb report corpus, a trained prediction model, measured RAG results,
or a clean-environment Docker deployment. Historical replay will always be labelled as replay, never as live data. Synthetic fixtures are unit-test data
only and are not research samples.

## Verified foundation

- FFWC/BWDB public material verifies 10 Jamuna stations with stable IDs,
  danger levels, administrative locations, and timestamped snapshots.
- NASA GPM IMERG Final/Late products are suitable in principle for historical
  training and operational-style replay after Earthdata/GES DISC authorization.
- ReliefWeb can support a citation-grade report corpus after approval of an
  API `appname`; HDX is complementary and licensed per dataset.
- Prediction remains gated until historical FFWC observations, coordinates,
  timezone, contemporaneous danger levels, licence terms, and label balance
  are verified.

See `DATA_AUDIT.md`, `data_source_inventory.csv`, `PROGRESS.md`, `REPORT.md`,
`docs/ARCHITECTURE.md`, and `docs/ACCESS_REQUESTS.md`.

## Implementation status

| Component | Status |
|---|---|
| Event schemas, provenance, deduplication, replay labelling | Implemented + unit tested |
| Producer/consumer interfaces, retry, dead-letter handling | Implemented with fakes + unit tested; Kafka integration blocked |
| PostgreSQL/PostGIS/pgvector migrations and dbt layers | Implemented + statically validated; database/dbt execution blocked |
| Neo4j schema, provenance guards, Cypher builders | Implemented + unit/static tested; Neo4j execution blocked |
| Prediction labels/features/splits/metrics/baseline/gate | Implemented + unit tested; real training gated |
| Four RAG configurations and evaluation harness | Implemented with in-memory contract retrievers + unit tested; real corpus/benchmark gated |
| Streamlit dashboard | Implemented with honest blocked/empty states; browser/service run blocked |
| Docker Compose | Implemented + statically validated; clean deployment blocked |
| Research results | Not started; no performance claims |

## Architecture

```text
FFWC river observations ─┐
NASA GPM IMERG rainfall ─┼─> Python producers ─> Kafka topics
Official flood reports ──┘                         │
                                                   v
                                      PostgreSQL + PostGIS + pgvector
                                      Bronze / Silver / Gold + dbt
                                                   │
                         ┌─────────────────────────┼─────────────────────────┐
                         v                         v                         v
                  Neo4j knowledge graph     Prediction evaluation     Hybrid Graph-RAG
                         └─────────────────────────┼─────────────────────────┘
                                                   v
                                           Streamlit dashboard
```

## Local verification

The unit/contract suite uses Python's standard library and labelled synthetic
fixtures:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python scripts/validate_phase1.py
.venv/bin/python scripts/validate_static.py
.venv/bin/python -m unittest discover -s tests/unit -v
```

At this milestone the suite contains **200 passing unit/contract tests**.
These commands do not prove that Kafka, PostgreSQL, dbt, Neo4j, Streamlit, or
Docker services run. Integration and end-to-end requirements are documented
under `tests/integration/` and `tests/end_to_end/`.

## Deployment intent

`docker-compose.yml` defines Kafka, PostgreSQL with PostGIS/pgvector, Neo4j,
application services, health checks, persistent volumes, and environment
configuration. Copy `.env.example` to `.env`, replace placeholder secrets
locally, and never commit `.env`. A clean deployment still requires a
Docker-capable environment and approved source access.

## Scope and claim discipline

The project is limited to the Jamuna River Basin, river observations/warnings,
satellite rainfall, official flood reports, one 24-hour danger-level
prediction task if the data gate passes, one knowledge graph, one Hybrid
Graph-RAG system, and one dashboard. Kubernetes, Flink, Airflow, Prefect,
multi-agent systems, and unnecessary deep-learning architectures are out of
scope.

No API keys, credentials, passwords, restricted report corpus, or unlicensed
source sample are committed.
