# Research and Engineering Report

**Project:** An End-to-End Streaming Data Engineering and Hybrid Graph-RAG Framework for Evidence-Grounded River Flood Intelligence  
**Study area:** Jamuna River Basin, Bangladesh  
**Status date:** 20 December 2026

## Executive status

Phase 1 established a conditional-go foundation and three external access
gates. This milestone adds source-agnostic engineering contracts and testable
components that do not depend on guessed FFWC endpoints, NASA numeric data,
ReliefWeb corpus access, or Docker.

No flood-prediction performance, RAG superiority, live-data flow, or
full-stack deployment result is claimed. Synthetic fixtures are used only for
unit/contract tests and are not research data.

## What is verified

- The Phase 1 source audit and its limitations in `DATA_AUDIT.md`.
- Pure Python event, streaming-handler, graph-guard, prediction-evaluation,
  RAG-orchestration, dashboard-state, and monitoring logic through unit tests
  with dependency-injected fakes.
- Static structure of warehouse SQL, dbt models/tests, Cypher, Docker Compose,
  environment templates, and Streamlit code.

Final verification: Phase 1 validator passed; static validator passed 13
checks with 0 warnings (56 Python files compile, 28 SQL files, 3 Cypher
files); and **200 unit/contract tests passed**. Exact commands are recorded
in `PROGRESS.md`. These results verify source-agnostic contracts and static
artifacts only, not live services or research performance.

## What is integration-blocked

| Area | Blocker | Evidence still required |
|---|---|---|
| FFWC ingestion | Developer documentation/history/coordinates/timezone/licence gated | Registered docs + permitted sample + schema validation |
| NASA rainfall ingestion | Earthdata Login + GES DISC authorization | Small Final/Late subset + units/schema validation |
| ReliefWeb corpus | Approved API `appname` | Verified count queries + provenance-preserving harvest |
| Kafka/PostgreSQL/dbt/Neo4j | Services unavailable in this VM | Docker-capable integration run |
| Prediction | Historical labels/class balance unknown | Chronological labelled dataset + gate decision |
| RAG benchmark | No approved report corpus or verified gold benchmark | Fixed questions/answers/evidence from real sources |
| Dashboard/Docker | Streamlit/Docker unavailable here | Clean-environment deployment and browser check |

## Evaluation design

### Prediction

If the historical-data gate passes, the label for station `s` at issue time
`t` is whether the observed level at `t + 24h` is at or above the
contemporaneous danger level in the same datum. Features may use only data
available by `t`. Evaluation will be chronological and station-aware, with a
simple baseline, one ML model, precision, recall, F1, PR-AUC, confusion
matrix, class-imbalance reporting, and geographic-generalization analysis.

### Hybrid Graph-RAG

Four configurations will use the same verified benchmark:

1. Vector RAG;
2. Vector RAG + SQL;
3. Vector RAG + Knowledge Graph;
4. Full Hybrid Graph-RAG.

Metrics will cover answer correctness, evidence retrieval precision/recall,
multi-hop accuracy, citation correctness, and latency. No configuration will
be described as superior unless the measured benchmark supports it.

### Data engineering and reliability

The integration evaluation will measure ingestion latency, throughput,
consumer lag, data-quality failures, duplicate handling, malformed-event
handling, consumer restart, database interruption, missing source data, and
historical replay. Unit-test fake throughput is not a substitute for these
service-level measurements.

## Limitations

- Station coordinates for the full Jamuna set remain unverified.
- FFWC timezone, historical depth, danger-level history, and licence remain
  unverified.
- IMERG Final/Late distribution shift and latency must be handled explicitly.
- Jamuna relevance in ReliefWeb reports is derived from text, not an official
  geographic tag.
- Report redistribution is restricted; citations and permitted excerpts are
  the publishable default.
