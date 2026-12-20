# Warehouse (PostgreSQL + PostGIS + pgvector + dbt)

Static artifacts only: PostgreSQL, dbt and Docker are unavailable in the
audit VM (`DATA_AUDIT.md` §8), so nothing here has been executed against a
live database yet. The design encodes the audit's gates rather than assuming
them away.

## Layout

```text
warehouse/
├── migrations/            # ordered DDL, applied before dbt
│   ├── 001_extensions_schemas.sql        postgis / vector / pgcrypto / pg_trgm; bronze/silver/gold
│   ├── 002_provenance_and_bronze.sql     sources registry, ingestion batches, raw payload tables
│   ├── 003_silver.sql                    stations, danger-level history, cleaned observations/reports
│   ├── 004_gold.sql                      latest/daily/feature-ready, chunks, predictions, RAG eval
│   └── 005_indexes.sql                   GiST, HNSW vector, temporal, trigram, queue indexes
├── models/
│   ├── bronze/            # sources + staging views over raw tables
│   ├── silver/            # incremental models merging into migration tables
│   └── gold/              # latest / daily summary / feature-ready
├── macros/                # generic dbt tests: non_negative, within_range
├── tests/                 # dbt singular tests (duplicates, coords, rainfall, ...)
├── dbt_project.yml
├── profiles.yml.example   # env-var credentials only; copy outside the repo
└── validation.py          # pure-Python mirrors of silver validity rules
```

## Decisions grounded in the audit

- **No seed data at all.** The 10 audited Jamuna stations are not seeded —
  not even IDs/names — and danger levels are never stored as timeless station
  attributes. Stations enter only from verified source snapshots;
  `silver.danger_level_history` stores dated/snapshot levels with evidence,
  and only `is_label_grade` rows (dated, known datum) may supply labels.
- **Coordinates nullable and provenanced.** Latitude/longitude are a pair or
  absent, require `coordinate_source_id` + `coordinate_evidence`, and feed a
  generated PostGIS `geom`. Nine of ten stations have no verified coordinates
  and the tenth is conflicting, so the column starts empty by design.
- **No guessed FFWC schema.** Bronze stores the untouched `raw_payload` plus
  generic parser-populated `*_raw` text columns. A source parser is written
  only after FFWC registration supplies the real schema; no endpoint path is
  referenced anywhere in this slice.
- **Missing stays missing.** `-`/blank water levels become `NULL` with
  `quality_flag = 'missing_at_source'`, never 0.
- **Datum and timezone are explicit.** `datum IN ('mMSL','mPWD','unknown')`;
  exceedance (`above_danger_level`) is `NULL` unless level, danger level and
  datum line up. `source_timezone`/`timezone_confirmed` record that the FFWC
  timezone convention is unconfirmed; original timestamp strings are kept.
- **Timestamps stay separate:** observation, publication, aggregator-created,
  source-available (IMERG latency) and system-ingested are distinct columns.
  `ingestion_mode` (`live`/`replay`/`historical_backfill`/
  `synthetic_test`/`unknown`) labels replay as replay, and synthetic
  rows are excluded from every gold view/model.
- **Leakage guards in gold:** rainfall antecedents count only rows with
  `available_at <= issue_at`; the 24-hour label is filled only on an exact
  `t + 24h` same-mode observation with a same-datum danger level. No
  tolerance is guessed while cadence/timezone are unverified, so the label
  stays `NULL` until real history justifies one.
- **Rainfall identity travels with the value:** product short name, run
  (Early/Late/Final) and version are `NOT NULL`; accumulation/rate are
  non-negative; a station match requires a stated `matching_method`.
- **Reports:** original author organisation is credited (not the aggregator);
  Jamuna relevance is derived with method + evidence snippet, defaulting to
  `unassessed`; body storage defaults to `private_research_only`.
- **Document chunks** carry denormalised citation metadata and a
  `vector(384)` embedding (placeholder dimension for a CPU-lightweight model;
  reconcile with the chosen model — changing it is a migration). Embedding
  and `embedding_model` must be set together. HNSW cosine index requires
  pgvector ≥ 0.5; otherwise fall back to IVFFlat and record the change.
- **Prediction/RAG-eval tables** exist so the gated experiment has a
  leakage-safe home (`feature_cutoff_at <= issue_at`, chronological splits
  only — there is no random-split value). Their existence claims no model,
  benchmark, or result.

## dbt notes

- Silver/gold table models are **incremental merges into the
  migration-created tables**, so DDL constraints stay authoritative; run
  migrations first, then `dbt build`. Singular tests reference
  migration-created columns (e.g. `observation_id`) for the same reason.
- `schema.yml` files use `unique`/`not_null`/`relationships`/
  `accepted_values` plus the custom `non_negative`/`within_range` generic
  tests. Source freshness is intentionally absent: cadence is unverified.
- Application-written gold tables (chunks, predictions, RAG results) are
  declared as dbt sources with column tests.

## Integration blockers (need a Docker-capable environment)

1. Apply migrations on PostgreSQL with PostGIS + pgvector; verify generated
   columns (`geom`, `above_danger_level`), `NULLS NOT DISTINCT` unique index
   (PostgreSQL 15+), and the HNSW index against the shipped pgvector version.
2. `dbt parse`/`dbt build` against that database; confirm incremental merge
   behaviour with the pre-created constrained tables.
3. Reconcile `vector(384)` with the embedding model actually selected.
4. Source parsers/producers remain gated on FFWC registration, NASA Earthdata
   authorization, and a ReliefWeb `appname`.
