# Warehouse

PostgreSQL + PostGIS + pgvector warehouse with dbt transformations
for the River Severn flood-intelligence system (non-tidal reach,
Montford to Haw Bridge, England; the tidal Gloucester-Sharpness
reach is excluded from prediction).

**Verification status:** executed and verified end to end:
PostgreSQL 16.4, PostGIS 3.4.3, pgvector 1.0.0, migrations 001–007,
dbt PASS=108. Exact Docker/Postgres-Dockerfile build verified in
GitHub Actions (https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962).

## Layout

```
warehouse/
├── migrations/
│   ├── 001_extensions_schemas.sql    PostGIS/pgvector/pgcrypto/pg_trgm; bronze/silver/gold
│   ├── 002_provenance_and_bronze.sql source registry + raw payload tables
│   ├── 003_silver.sql                stations, threshold history, cleaned observations/reports
│   ├── 004_gold.sql                  latest/feature-ready views, daily summary, chunks, predictions, RAG eval
│   ├── 005_indexes.sql               GiST/HNSW/temporal/lookup indexes
│   ├── 006_dbt_incremental_compatibility.sql  generated-column + snapshot dedupe fixes
│   └── 007_pgvector_evidence_chunks.sql       gold.evidence_chunks vector(384) + HNSW
├── models/
│   ├── bronze/                       staging views over bronze raw tables (+ _sources.yml)
│   ├── silver/                       stations, threshold_history, river/rainfall observations, flood_reports
│   └── gold/                         station_latest_observation, station_daily_summary, feature_ready_*
├── tests/                            dbt singular tests
├── macros/test_non_negative.sql      non_negative / within_range generic tests
├── dbt_project.yml
├── profiles.yml.example              copy outside the repo; env-var credentials only
└── validation.py                     pure-Python mirrors of silver rules
```

## Design rules

- **No seed data at all.** Severn stations and thresholds enter only
  from provenanced source records. Audited reference values (e.g.
  Bewdley bankfull 420 m3/s, QMED 341.471 m3/s, Q05 207 m3/s; Haw
  Bridge bankfull 460 m3/s) live in `../DATA_AUDIT.md`, not in SQL.
- **Thresholds are dated history.** `silver.threshold_history` stores
  bankfull/QMED/Q05 flows (m3/s) with effective dates, snapshot time,
  source and evidence. Snapshot rows are never label-grade; only a
  verified dated threshold may supply next-water-day labels.
- **Licence-aware bronze.** EA data is Open Government Licence; raw
  NRFA data is restricted and must not be redistributed, so raw NRFA
  payloads stay in the gitignored local cache and only derived
  thresholds/catchment values are loaded with citation. See
  `../docs/DATA_ACCESS_AND_LICENCES.md`.
- **Missing stays missing.** Blank source flow/level becomes NULL with
  `quality_flag='missing_at_source'`, never 0. Exceedance
  (`above_bankfull`, `above_qmed`) is NULL unless flow and the
  threshold in force both exist.
- **Datum and timezone are explicit.** Level `datum` is one of
  `mAOD` / `station_datum` / `unknown`; `water_day` is the
  source-defined day label carried verbatim, with
  `source_timezone`/`timezone_confirmed` recording the convention
  from source metadata rather than assuming one.
- **Prediction scope flags.** Stations carry `is_tidal` and
  `in_prediction_scope`; tidal or unclassified stations are out of
  scope. A dbt singular test enforces this.
- **Leakage guards in gold.** Rainfall antecedents require
  `available_at <= issue_at`; next-water-day bankfull/QMED labels
  aggregate the following water day at the same station and ingestion
  mode, and stay NULL when that day has no usable flow/threshold pair.
- **Derived relevance.** `severn_relevance` on flood warnings/reports
  is derived by flood-area match or text screening with method +
  evidence, defaulting to `unassessed`; it is never an official
  source tag. Body-storage rights default to `metadata_only` until
  the per-source licence is recorded (EA Historic Flood Warnings,
  2006-2026, are OGL).
- **Synthetic quarantine.** `synthetic_test` rows are excluded from
  every gold view; a dbt singular test checks this.

## Running

See `../docs/DEMO.md`. The consumer worker applies migrations
001–007 idempotently; the dbt Compose service runs
`dbt build --project-dir warehouse --profiles-dir warehouse`
(env-only credentials in `profiles.yml`). Verified dbt result
2026-12-20: PASS=108 WARN=0 ERROR=0.
