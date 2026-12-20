# Architecture and verification boundaries

## Purpose

This document describes the source-agnostic architecture implemented while
FFWC/BWDB developer access, NASA Earthdata/GES DISC authorization, a ReliefWeb
approved `appname`, and a Docker-capable integration environment are pending.
It does not claim that real source ingestion or full-stack deployment has run.

## Data flow

```mermaid
flowchart LR
    FFWC[FFWC river observations<br/>access gated] --> P[Python source adapters]
    NASA[NASA GPM IMERG rainfall<br/>authorization gated] --> P
    RW[ReliefWeb flood reports<br/>appname gated] --> P
    P --> K[Kafka topics<br/>river / rainfall / reports]
    K --> C[Validated consumers<br/>dedupe + dead letter]
    C --> B[(PostgreSQL bronze)]
    B --> S[(Silver cleaned observations)]
    S --> G[(Gold analytical tables)]
    G --> KG[Neo4j knowledge graph]
    G --> PRED[24-hour danger-level<br/>prediction gate + evaluation]
    G --> SQL[SQL evidence retrieval]
    KG --> GR[Graph evidence retrieval]
    B --> V[pgvector document retrieval]
    V --> RAG[Four-configuration<br/>Hybrid Graph-RAG evaluation]
    SQL --> RAG
    GR --> RAG
    PRED --> DASH[Streamlit dashboard]
    RAG --> DASH
    G --> DASH
```

## Cross-cutting contracts

1. **Timestamp provenance:** observation time, source publication time, and
   system ingestion time are separate fields. All stored datetimes must be
   timezone-aware.
2. **Mode honesty:** `live`, `delayed`, `historical_replay`, and
   `synthetic_test` are distinct. Replay and synthetic fixtures can never be
   presented as live observations.
3. **No guessed source contract:** FFWC endpoints/auth/schema, station
   coordinates/history, NASA numeric samples, and ReliefWeb counts/corpus are
   not invented. Source adapters fail closed until access is configured from
   verified documentation.
4. **Missing is not zero:** missing water levels, rainfall, coordinates, and
   danger levels remain missing and are quarantined or excluded according to
   explicit rules.
5. **Datum discipline:** water level and danger level comparisons require a
   recorded datum and contemporaneous danger level.
6. **Leakage discipline:** prediction features and rainfall must have been
   available by issue time; labels use the station state 24 hours later.
7. **Evidence discipline:** RAG answers cite retrieved evidence or state that
   evidence is insufficient. Graph edges require provenance.
8. **Licence discipline:** restricted report text and unlicensed source samples
   are not committed. Published artifacts preserve metadata, citations, and
   permitted excerpts only.

## Verification levels

| Level | Meaning at this milestone |
|---|---|
| Implemented + unit/contract tested | Pure Python logic exercised with fakes and labelled synthetic fixtures |
| Implemented but integration-blocked | SQL/dbt/Cypher/Compose/Streamlit artifacts statically checked; real service not run here |
| Not started / gated | Requires approved source access, real historical data, or Docker-capable environment |

The distinction is maintained in `README.md`, `PROGRESS.md`, and `REPORT.md`.
