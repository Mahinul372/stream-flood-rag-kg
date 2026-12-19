# An End-to-End Streaming Data Engineering and Hybrid Graph-RAG Framework for Evidence-Grounded River Flood Intelligence

**Research focus:** Bangladesh's Jamuna River Basin

**Central research question:** Does integrating streaming river observations, structured geospatial data, and knowledge-graph relationships improve the factual accuracy and evidence retrieval capabilities of AI-powered flood intelligence?

## Current status: Phase 1 data audit complete; implementation gated

This repository currently contains the verified Phase 1 data-source audit. It does **not** yet contain a working streaming pipeline, warehouse, knowledge graph, prediction model, RAG system, or dashboard, and it makes no performance claims.

The audit reached a **conditional go** decision:

- FFWC/BWDB public material verifies **10 Jamuna stations** with stable station IDs, danger levels, administrative locations, and timestamped water-level snapshots.
- NASA GPM IMERG provides a technically suitable rainfall record for spatial and temporal matching, with Final Run data recommended for historical research and Late Run data for operational-style replay.
- ReliefWeb can support a citation-grade flood-report corpus, subject to an approved API `appname` and its reuse restrictions. HDX is a complementary dataset catalogue, not a substitute report archive.
- The prediction experiment is **not yet approved for implementation**. FFWC developer documentation and historical records are registration-gated in the public material audited; station coordinates, timezone, historical depth, danger-level history, and licence terms remain unverified.
- No numeric NASA sample was downloaded because granule access requires Earthdata Login and GES DISC authorization. No ReliefWeb corpus was downloaded because API access requires a pre-approved `appname`.

See [`DATA_AUDIT.md`](DATA_AUDIT.md) for evidence and limitations, [`data_source_inventory.csv`](data_source_inventory.csv) for the machine-readable source inventory, and [`PROGRESS.md`](PROGRESS.md) for phase and acceptance status.

## Scope

The project is deliberately limited to:

- one study area: the Jamuna River Basin;
- river-level observations and flood warnings;
- satellite rainfall observations;
- official flood reports;
- one 24-hour danger-level prediction task, if the historical-data gate passes;
- one knowledge graph;
- one Hybrid Graph-RAG system with four retrieval configurations; and
- one Streamlit dashboard.

Historical replay will always be labelled as replay. It will never be described as live data.

## Planned architecture

The target architecture, subject to the data-access gates in the audit, is:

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
                  Neo4j knowledge graph     Prediction experiment     Hybrid Graph-RAG
                         └─────────────────────────┼─────────────────────────┘
                                                   v
                                           Streamlit dashboard
```

Planned technologies are Python, Apache Kafka, PostgreSQL with PostGIS and pgvector, dbt, Neo4j, Streamlit, and Docker Compose. Kubernetes, Flink, Airflow, Prefect, multi-agent systems, and unnecessary deep-learning architectures are out of scope.

## Data-access gates before Phase 2

Implementation of source-specific ingestion should not begin until the following are resolved:

1. **FFWC/BWDB registration:** endpoint paths, authentication, response schema, historical depth and granularity, station coordinates, timezone, warning format, rate limits, danger-level history, and reuse terms.
2. **NASA Earthdata:** a free Earthdata Login with NASA GESDISC DATA ARCHIVE authorization, followed by a small Jamuna-basin subset and schema/unit validation.
3. **ReliefWeb:** a pre-approved API `appname`, followed by verified count queries and a provenance-preserving corpus harvest.
4. **Prediction feasibility:** enough chronological, station-aware examples with contemporaneous danger levels and positive/negative labels to support honest temporal evaluation.

If FFWC history or labels are insufficient, the prediction task must be redesigned and documented before model implementation. Positive examples will not be manufactured.

## Repository contents at this milestone

```text
.
├── README.md
├── DATA_AUDIT.md
├── PROGRESS.md
├── data_source_inventory.csv
├── data/
│   └── sample/
│       └── README.md
├── scripts/
│   └── validate_phase1.py
└── tests/
    └── unit/
        └── test_phase1_artifacts.py
```

## Validate the Phase 1 artifacts

Python 3.12 was used for the audit validation. The checks use only the standard library:

```bash
python3 scripts/validate_phase1.py
python3 -m unittest discover -s tests/unit -v
```

These checks verify required files, the exact project title, inventory structure, source coverage, station-table completeness, and the absence of unsupported “live” or performance claims in the Phase 1 documents. They do not validate external services that remain credential-gated.

## Evidence and attribution

- River observations and danger levels: Flood Forecasting & Warning Centre (FFWC), Bangladesh Water Development Board (BWDB), subject to terms confirmed at registration.
- Rainfall: NASA Global Precipitation Measurement (GPM) Integrated Multi-satellitE Retrievals for GPM (IMERG), with dataset DOI citation and access date required for any downloaded product.
- Flood reports: original reporting organizations as named in ReliefWeb/HDX metadata; ReliefWeb or HDX must not be credited as the author when another organization produced the report.

No API keys, credentials, passwords, or restricted report corpus are committed to this repository.
