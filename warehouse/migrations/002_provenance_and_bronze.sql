-- 002_provenance_and_bronze.sql
-- Source provenance registry + bronze raw tables.
--
-- Design notes (grounded in DATA_AUDIT.md):
-- * No FFWC endpoint path, payload key, cadence, timezone, or licence is
--   assumed: developer documentation is registration-gated. Bronze therefore
--   stores the untouched raw payload plus generic, parser-populated *_raw
--   text columns. A source-specific parser may only be written after the
--   registered schema is obtained.
-- * Observation, publication, source-ingestion and system-ingestion
--   timestamps are separate columns and must never be conflated.
-- * Historical replay is labelled via ingestion_mode and must never be
--   presented as live. Synthetic rows exist only for unit tests and are
--   quarantined from gold by construction (see 004/005 + dbt tests).

BEGIN;

-- ---------------------------------------------------------------- provenance
CREATE TABLE IF NOT EXISTS bronze.sources (
    source_id          text PRIMARY KEY,
    source_name        text NOT NULL,
    publisher          text NOT NULL,
    source_type        text NOT NULL
        CHECK (source_type IN ('river_observation', 'rainfall', 'flood_report',
                               'geospatial_context', 'synthetic_test', 'other')),
    homepage_url       text,
    -- Licence is 'unknown' until verified per source (FFWC) / per dataset (HDX);
    -- ReliefWeb redistribution is restricted. Never default to open.
    licence_status     text NOT NULL DEFAULT 'unknown'
        CHECK (licence_status IN ('unknown', 'restricted', 'open_with_attribution',
                                  'open', 'per_dataset')),
    attribution_text   text,
    access_gate_status text NOT NULL DEFAULT 'gated'
        CHECK (access_gate_status IN ('gated', 'approved', 'not_required', 'revoked')),
    access_notes       text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (updated_at >= created_at)
);
COMMENT ON TABLE bronze.sources IS
    'Provenance registry. Rows are added by operators after access approval; no source is seeded as approved.';

CREATE TABLE IF NOT EXISTS bronze.ingestion_batches (
    batch_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id      text NOT NULL REFERENCES bronze.sources (source_id),
    ingestion_mode text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    record_count   integer CHECK (record_count IS NULL OR record_count >= 0),
    notes          text,
    CHECK (finished_at IS NULL OR finished_at >= started_at)
);

-- Shared bronze shape, repeated per stream so each keeps its own raw columns.
CREATE TABLE IF NOT EXISTS bronze.river_observations_raw (
    bronze_record_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id           text NOT NULL REFERENCES bronze.sources (source_id),
    batch_id            uuid REFERENCES bronze.ingestion_batches (batch_id),
    source_record_id    text,               -- stable id from source, if it provides one
    raw_payload         jsonb NOT NULL,     -- untouched source payload
    raw_text            text,               -- untouched text/PDF-extract, if applicable
    payload_hash        text NOT NULL CHECK (char_length(payload_hash) >= 32),
    -- Generic parser-populated fields (text on purpose: unvalidated).
    station_id_raw      text,
    station_name_raw    text,
    river_name_raw      text,
    water_level_raw     text,               -- may be '-' / blank = missing, never 0
    danger_level_raw    text,
    datum_raw           text,               -- e.g. mMSL vs mPWD; unverified until gated docs
    observed_at_raw     text,               -- original timestamp string, timezone unverified
    source_observed_at  timestamptz,        -- parsed only once timezone is confirmed
    source_published_at timestamptz,
    ingested_at         timestamptz NOT NULL DEFAULT now(),
    ingestion_mode      text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    kafka_topic         text,
    kafka_partition     integer CHECK (kafka_partition IS NULL OR kafka_partition >= 0),
    kafka_offset        bigint  CHECK (kafka_offset IS NULL OR kafka_offset >= 0),
    processing_status   text NOT NULL DEFAULT 'pending'
        CHECK (processing_status IN ('pending', 'accepted', 'quarantined')),
    quarantine_reason   text,
    CHECK ((processing_status = 'quarantined') = (quarantine_reason IS NOT NULL)),
    CHECK (source_observed_at IS NULL OR source_published_at IS NULL
           OR source_published_at >= source_observed_at - interval '1 day')
);
-- One bronze row per source record; replay of the same record is a new batch
-- only if the source id differs, otherwise it is a duplicate delivery.
CREATE UNIQUE INDEX IF NOT EXISTS uq_bronze_river_source_record
    ON bronze.river_observations_raw (source_id, source_record_id)
    WHERE source_record_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_bronze_river_kafka_position
    ON bronze.river_observations_raw (kafka_topic, kafka_partition, kafka_offset)
    WHERE kafka_topic IS NOT NULL AND kafka_offset IS NOT NULL;

CREATE TABLE IF NOT EXISTS bronze.rainfall_raw (
    bronze_record_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id           text NOT NULL REFERENCES bronze.sources (source_id),
    batch_id            uuid REFERENCES bronze.ingestion_batches (batch_id),
    source_record_id    text,
    raw_payload         jsonb NOT NULL,
    payload_hash        text NOT NULL CHECK (char_length(payload_hash) >= 32),
    -- NASA IMERG identity must travel with every value (run/version shift risk).
    product_short_name_raw text,            -- e.g. audited GPM_3IMERG* names, set at ingest
    run_raw             text,               -- Early / Late / Final, validated in silver
    product_version_raw text,
    period_start_raw    text,
    period_end_raw      text,
    accumulation_mm_raw text,
    rate_mm_per_hr_raw  text,               -- half-hourly rate; accumulation = rate * 0.5 hr
    grid_cell_wkt_raw   text,               -- subset geometry as supplied, unvalidated
    source_observed_at  timestamptz,
    source_available_at timestamptz,        -- latency: when this run became available
    ingested_at         timestamptz NOT NULL DEFAULT now(),
    ingestion_mode      text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    kafka_topic         text,
    kafka_partition     integer CHECK (kafka_partition IS NULL OR kafka_partition >= 0),
    kafka_offset        bigint  CHECK (kafka_offset IS NULL OR kafka_offset >= 0),
    processing_status   text NOT NULL DEFAULT 'pending'
        CHECK (processing_status IN ('pending', 'accepted', 'quarantined')),
    quarantine_reason   text,
    CHECK ((processing_status = 'quarantined') = (quarantine_reason IS NOT NULL)),
    CHECK (source_available_at IS NULL OR source_observed_at IS NULL
           OR source_available_at >= source_observed_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bronze_rainfall_source_record
    ON bronze.rainfall_raw (source_id, source_record_id)
    WHERE source_record_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS bronze.flood_reports_raw (
    bronze_record_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id           text NOT NULL REFERENCES bronze.sources (source_id),
    batch_id            uuid REFERENCES bronze.ingestion_batches (batch_id),
    source_record_id    text,               -- e.g. ReliefWeb report id, after appname approval
    raw_payload         jsonb NOT NULL,     -- private research copy; redistribution restricted
    payload_hash        text NOT NULL CHECK (char_length(payload_hash) >= 32),
    title_raw           text,
    source_org_raw      text,               -- original reporting organisation, not the aggregator
    canonical_url_raw   text,
    original_url_raw    text,
    -- ReliefWeb semantics (audited): date.original = publication,
    -- date.created = added to ReliefWeb, date.changed = last change.
    published_at_raw    text,
    source_published_at timestamptz,
    source_created_at   timestamptz,
    source_changed_at   timestamptz,
    ingested_at         timestamptz NOT NULL DEFAULT now(),
    ingestion_mode      text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    processing_status   text NOT NULL DEFAULT 'pending'
        CHECK (processing_status IN ('pending', 'accepted', 'quarantined')),
    quarantine_reason   text,
    CHECK ((processing_status = 'quarantined') = (quarantine_reason IS NOT NULL)),
    CHECK (source_changed_at IS NULL OR source_created_at IS NULL
           OR source_changed_at >= source_created_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bronze_reports_source_record
    ON bronze.flood_reports_raw (source_id, source_record_id)
    WHERE source_record_id IS NOT NULL;

-- Station reference snapshots as received (bulletin/station-page style rows).
-- Snapshot danger levels are evidence at snapshot time only, NOT timeless
-- constants and NOT labels (audit: datum/history inconsistencies exist).
CREATE TABLE IF NOT EXISTS bronze.station_snapshots_raw (
    bronze_record_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id           text NOT NULL REFERENCES bronze.sources (source_id),
    batch_id            uuid REFERENCES bronze.ingestion_batches (batch_id),
    source_record_id    text,
    raw_payload         jsonb NOT NULL,
    payload_hash        text NOT NULL CHECK (char_length(payload_hash) >= 32),
    station_id_raw      text,
    station_name_raw    text,
    river_name_raw      text,
    district_raw        text,
    upazila_raw         text,
    danger_level_raw    text,
    datum_raw           text,
    snapshot_at_raw     text,
    source_observed_at  timestamptz,        -- snapshot time, if timezone confirmed
    ingested_at         timestamptz NOT NULL DEFAULT now(),
    ingestion_mode      text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    processing_status   text NOT NULL DEFAULT 'pending'
        CHECK (processing_status IN ('pending', 'accepted', 'quarantined')),
    quarantine_reason   text,
    CHECK ((processing_status = 'quarantined') = (quarantine_reason IS NOT NULL))
);

COMMIT;
