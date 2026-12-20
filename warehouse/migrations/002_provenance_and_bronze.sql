-- 002_provenance_and_bronze.sql
-- Source provenance registry + bronze raw tables (River Severn).
--
-- Design notes (grounded in DATA_AUDIT.md and
-- docs/DATA_ACCESS_AND_LICENCES.md):
-- * EA real-time flood monitoring, EA Hydrology and EA Historic Flood
--   Warnings are Open Government Licence data; NRFA raw data must not
--   be redistributed, so raw NRFA payloads stay in the local cache and
--   only derived thresholds/catchment values enter the warehouse with
--   citation. IMERG is an optional, not-yet-validated ablation input.
-- * Bronze stores the untouched raw payload plus generic,
--   parser-populated *_raw text columns. No source field is guessed:
--   parsers populate *_raw only from fields verified in the audit.
-- * Observation, publication, source-ingestion and system-ingestion
--   timestamps are separate columns and must never be conflated.
-- * Historical replay is labelled via ingestion_mode and must never be
--   presented as live. Synthetic rows exist only for unit tests and are
--   quarantined from gold by construction (see 004 + dbt tests).

BEGIN;

-- ---------------------------------------------------------------- provenance
CREATE TABLE IF NOT EXISTS bronze.sources (
    source_id          text PRIMARY KEY,
    source_name        text NOT NULL,
    publisher          text NOT NULL,
    source_type        text NOT NULL
        CHECK (source_type IN ('river_observation', 'rainfall', 'flood_report',
                               'flood_warning', 'threshold_reference',
                               'geospatial_context', 'synthetic_test', 'other')),
    homepage_url       text,
    -- Licence is recorded per source from the audit: EA sources are
    -- 'open_with_attribution' (OGL), NRFA raw data is 'restricted',
    -- IMERG is open with dataset citation. Never default to open.
    licence_status     text NOT NULL DEFAULT 'unknown'
        CHECK (licence_status IN ('unknown', 'restricted', 'open_with_attribution',
                                  'open', 'per_dataset')),
    attribution_text   text,
    access_gate_status text NOT NULL DEFAULT 'gated'
        CHECK (access_gate_status IN ('gated', 'approved', 'not_required', 'revoked')),
    access_notes       text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    modified_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (modified_at >= created_at)
);
COMMENT ON TABLE bronze.sources IS
    'Provenance registry. Rows are added by operators with licence/access status from DATA_AUDIT.md; no source is seeded.';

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
    raw_text            text,               -- untouched text extract, if applicable
    payload_hash        text NOT NULL CHECK (char_length(payload_hash) >= 32),
    -- Generic parser-populated fields (text on purpose: unvalidated).
    station_id_raw      text,
    station_name_raw    text,
    river_name_raw      text,
    flow_raw            text,               -- discharge as supplied (m3/s once parsed)
    water_level_raw     text,               -- stage as supplied; blank = missing, never 0
    datum_raw           text,               -- level datum as supplied, recorded verbatim
    water_day_raw       text,               -- source-defined day label, verbatim
    observed_at_raw     text,               -- original timestamp string
    source_observed_at  timestamptz,        -- parsed only with explicit timezone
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
    -- Rainfall identity travels with every value: EA rain gauge, NRFA
    -- catchment series, or (optional ablation) IMERG product/run.
    source_kind_raw     text,               -- ea_rain_gauge / nrfa_catchment / imerg
    gauge_id_raw        text,
    catchment_id_raw    text,
    product_short_name_raw text,
    run_raw             text,               -- IMERG Early / Late / Final, if applicable
    product_version_raw text,
    period_start_raw    text,
    period_end_raw      text,
    accumulation_mm_raw text,
    rate_mm_per_hr_raw  text,               -- half-hourly rate; accumulation = rate * 0.5 hr
    grid_cell_wkt_raw   text,               -- subset geometry as supplied, unvalidated
    source_observed_at  timestamptz,
    source_available_at timestamptz,        -- latency: when this value became available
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
    source_record_id    text,               -- warning/report id in the source system
    raw_payload         jsonb NOT NULL,     -- rights per source; see licence registry
    payload_hash        text NOT NULL CHECK (char_length(payload_hash) >= 32),
    title_raw           text,
    source_org_raw      text,               -- original publishing organisation
    canonical_url_raw   text,
    original_url_raw    text,
    flood_area_id_raw   text,               -- EA flood area, when the source gives one
    flood_area_name_raw text,
    warning_severity_raw text,              -- verbatim severity label, if a warning
    warning_type_raw    text,
    published_at_raw    text,
    source_published_at timestamptz,        -- issue/publication time
    source_created_at   timestamptz,        -- added to source system, if distinct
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

-- Station reference snapshots as received (EA station list / NRFA
-- station pages). Threshold values in a snapshot are evidence at
-- snapshot time only, NOT timeless constants: silver.threshold_history
-- stores them dated, with provenance, before any label use.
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
    catchment_raw       text,
    flood_area_id_raw   text,
    flood_area_name_raw text,
    latitude_raw        text,
    longitude_raw       text,
    is_tidal_raw        text,               -- tidal reach flag as supplied
    bankfull_flow_raw   text,               -- m3/s once parsed
    qmed_flow_raw       text,               -- m3/s once parsed
    q05_flow_raw        text,               -- m3/s once parsed
    snapshot_at_raw     text,
    source_observed_at  timestamptz,        -- snapshot time, if timezone explicit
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
