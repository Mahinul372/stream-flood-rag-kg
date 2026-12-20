-- 003_silver.sql
-- Cleaned, constrained observations. dbt silver models populate these tables
-- incrementally (unique_key merge), so DDL constraints here stay authoritative.
--
-- Honesty rules enforced here:
-- * Station coordinates are NULLABLE and are never seeded: only one audited
--   station had (conflicting) coordinates, the other nine are unverified.
-- * Danger level is a dated history, not a station constant. Labels must use
--   the level contemporaneous with the observation, in the same datum.
-- * Missing water level stays NULL with an explicit quality flag; '-' / blank
--   in bulletins must never become 0.
-- * Source timezone is stored, not assumed: Asia/Dhaka is plausible but
--   unconfirmed for FFWC, so observed_at_utc may only be filled once the
--   convention is confirmed (timezone_confirmed = true).

BEGIN;

CREATE TABLE IF NOT EXISTS silver.stations (
    station_id            text PRIMARY KEY,  -- stable source id, e.g. SW-prefixed FFWC id
    station_name          text NOT NULL,
    river_name            text,
    division              text,
    district              text,
    upazila               text,
    union_name            text,
    latitude              double precision
        CHECK (latitude IS NULL OR (latitude >= -90 AND latitude <= 90)),
    longitude             double precision
        CHECK (longitude IS NULL OR (longitude >= -180 AND longitude <= 180)),
    -- Coordinates are a pair: both present (with provenance) or both absent.
    CHECK ((latitude IS NULL) = (longitude IS NULL)),
    coordinate_source_id  text REFERENCES bronze.sources (source_id),
    coordinate_evidence   text,              -- document/field the coordinates came from
    coordinate_verified_at timestamptz,
    CHECK (latitude IS NULL OR (coordinate_source_id IS NOT NULL
                                AND coordinate_evidence IS NOT NULL)),
    geom                  geometry(Point, 4326)
        GENERATED ALWAYS AS (
            CASE WHEN latitude IS NULL THEN NULL
                 ELSE ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
            END
        ) STORED,
    source_id             text NOT NULL REFERENCES bronze.sources (source_id),
    first_seen_at         timestamptz,
    last_seen_at          timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CHECK (last_seen_at IS NULL OR first_seen_at IS NULL OR last_seen_at >= first_seen_at),
    CHECK (updated_at >= created_at)
);
COMMENT ON TABLE silver.stations IS
    'Station reference. No seed rows: stations enter only from verified source snapshots. Coordinates nullable until reconciled by station id.';

CREATE TABLE IF NOT EXISTS silver.danger_level_history (
    danger_level_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    station_id        text NOT NULL REFERENCES silver.stations (station_id),
    danger_level_m    numeric(8, 3) NOT NULL,
    datum             text NOT NULL
        CHECK (datum IN ('mMSL', 'mPWD', 'unknown')),
    effective_from    timestamptz,           -- NULL = effective date unknown (snapshot only)
    effective_to      timestamptz,
    snapshot_observed_at timestamptz,        -- when this value was seen in a source document
    -- Only a verified, dated, same-datum level may be used for labelling.
    is_label_grade    boolean NOT NULL DEFAULT false,
    CHECK (NOT is_label_grade OR (effective_from IS NOT NULL AND datum <> 'unknown')),
    CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from),
    source_id         text NOT NULL REFERENCES bronze.sources (source_id),
    source_record_id  text,
    bronze_record_id  uuid REFERENCES bronze.station_snapshots_raw (bronze_record_id),
    evidence_ref      text NOT NULL,         -- bulletin/page/record this value came from
    ingested_at       timestamptz NOT NULL DEFAULT now()
);
-- Same station/datum/effective-from from the same source must not duplicate.
CREATE UNIQUE INDEX IF NOT EXISTS uq_danger_level_history_event
    ON silver.danger_level_history
       (station_id, datum, effective_from, source_id, danger_level_m)
    NULLS NOT DISTINCT;

CREATE TABLE IF NOT EXISTS silver.river_observations (
    observation_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id         text NOT NULL REFERENCES bronze.sources (source_id),
    source_record_id  text NOT NULL,         -- unique per source (see index below)
    bronze_record_id  uuid NOT NULL
        REFERENCES bronze.river_observations_raw (bronze_record_id),
    station_id        text NOT NULL REFERENCES silver.stations (station_id),
    observed_at       timestamptz NOT NULL,  -- as interpreted; see timezone fields
    observed_at_original text,               -- original string, preserved verbatim
    source_timezone   text,                  -- NULL until confirmed by source docs
    timezone_confirmed boolean NOT NULL DEFAULT false,
    water_level_m     numeric(8, 3),         -- NULL = explicitly missing at source
    datum             text NOT NULL DEFAULT 'unknown'
        CHECK (datum IN ('mMSL', 'mPWD', 'unknown')),
    danger_level_m_at_observation numeric(8, 3),
    danger_level_datum text
        CHECK (danger_level_datum IS NULL
               OR danger_level_datum IN ('mMSL', 'mPWD', 'unknown')),
    -- Exceedance is only defined when level, danger level and datum all line up.
    above_danger_level boolean
        GENERATED ALWAYS AS (
            CASE WHEN water_level_m IS NULL
                      OR danger_level_m_at_observation IS NULL
                      OR datum = 'unknown'
                      OR danger_level_datum IS DISTINCT FROM datum
                 THEN NULL
                 ELSE water_level_m >= danger_level_m_at_observation
            END
        ) STORED,
    trend_3h_m        numeric(8, 3),
    change_24h_m      numeric(8, 3),
    quality_flag      text NOT NULL DEFAULT 'ok'
        CHECK (quality_flag IN ('ok', 'missing_at_source', 'suspect',
                                'datum_unverified', 'timezone_unverified',
                                'quarantined')),
    CHECK ((water_level_m IS NULL) = (quality_flag = 'missing_at_source')
           OR quality_flag = 'quarantined'),
    ingestion_mode    text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    ingested_at       timestamptz NOT NULL DEFAULT now(),
    -- A live observation cannot be ingested before it was observed.
    CHECK (ingestion_mode <> 'live' OR ingested_at >= observed_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_silver_river_source_record
    ON silver.river_observations (source_id, source_record_id);
-- One accepted value per station/instant/source/datum: revisions must
-- quarantine or supersede explicitly, not silently duplicate.
CREATE UNIQUE INDEX IF NOT EXISTS uq_silver_river_event
    ON silver.river_observations (station_id, observed_at, source_id, datum)
    WHERE quality_flag <> 'quarantined';

CREATE TABLE IF NOT EXISTS silver.rainfall_observations (
    rainfall_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id         text NOT NULL REFERENCES bronze.sources (source_id),
    source_record_id  text NOT NULL,
    bronze_record_id  uuid NOT NULL REFERENCES bronze.rainfall_raw (bronze_record_id),
    product_short_name text NOT NULL,        -- audited IMERG short name, set at ingest
    run               text NOT NULL
        CHECK (run IN ('Early', 'Late', 'Final', 'unknown')),
    product_version   text NOT NULL,
    period_start      timestamptz NOT NULL,
    period_end        timestamptz NOT NULL,
    CHECK (period_end > period_start),
    accumulation_mm   numeric(10, 4)
        CHECK (accumulation_mm IS NULL OR accumulation_mm >= 0),
    rate_mm_per_hr    numeric(10, 4)
        CHECK (rate_mm_per_hr IS NULL OR rate_mm_per_hr >= 0),
    CHECK (accumulation_mm IS NOT NULL OR rate_mm_per_hr IS NOT NULL),
    completeness_fraction numeric(5, 4)
        CHECK (completeness_fraction IS NULL
               OR (completeness_fraction >= 0 AND completeness_fraction <= 1)),
    random_error_mm_per_hr numeric(10, 4)
        CHECK (random_error_mm_per_hr IS NULL OR random_error_mm_per_hr >= 0),
    quality_index     numeric(6, 4),
    -- Spatial identity: grid geometry and/or a matched station. A station
    -- match requires a stated method; point extraction is indefensible until
    -- station coordinates are verified.
    grid_geom         geometry(Geometry, 4326),
    centroid_latitude  double precision
        CHECK (centroid_latitude IS NULL
               OR (centroid_latitude >= -90 AND centroid_latitude <= 90)),
    centroid_longitude double precision
        CHECK (centroid_longitude IS NULL
               OR (centroid_longitude >= -180 AND centroid_longitude <= 180)),
    CHECK ((centroid_latitude IS NULL) = (centroid_longitude IS NULL)),
    station_id        text REFERENCES silver.stations (station_id),
    matching_method   text
        CHECK (matching_method IS NULL OR matching_method IN
               ('containing_cell', 'neighbourhood_3x3_mean',
                'upstream_basin_areal', 'station_point', 'unmatched_grid')),
    CHECK (station_id IS NULL OR matching_method IS NOT NULL),
    CHECK (matching_method IS DISTINCT FROM 'station_point'
           OR station_id IS NOT NULL),
    available_at      timestamptz,           -- run latency: usable only after this
    CHECK (available_at IS NULL OR available_at >= period_end),
    ingestion_mode    text NOT NULL
        CHECK (ingestion_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                                  'synthetic_test', 'unknown')),
    ingested_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_silver_rainfall_source_record
    ON silver.rainfall_observations (source_id, source_record_id);

CREATE TABLE IF NOT EXISTS silver.flood_reports (
    report_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id         text NOT NULL REFERENCES bronze.sources (source_id),
    external_report_id text NOT NULL,        -- id in the source system
    bronze_record_id  uuid NOT NULL
        REFERENCES bronze.flood_reports_raw (bronze_record_id),
    title             text NOT NULL,
    source_org        text NOT NULL,         -- original author org, not aggregator
    canonical_url     text,
    original_url      text,
    language          text,
    published_at      timestamptz,           -- original publication (date.original)
    source_created_at timestamptz,           -- added to aggregator (date.created)
    source_changed_at timestamptz,
    ingested_at       timestamptz NOT NULL DEFAULT now(),
    CHECK (source_changed_at IS NULL OR source_created_at IS NULL
           OR source_changed_at >= source_created_at),
    -- Jamuna relevance is DERIVED from text, never an official source tag.
    jamuna_relevance  text NOT NULL DEFAULT 'unassessed'
        CHECK (jamuna_relevance IN ('unassessed', 'relevant', 'not_relevant')),
    relevance_method  text
        CHECK (relevance_method IS NULL OR relevance_method IN
               ('full_text_query', 'manual_screening', 'classifier')),
    relevance_evidence text,                 -- snippet showing why it was included
    CHECK (jamuna_relevance <> 'relevant'
           OR (relevance_method IS NOT NULL AND relevance_evidence IS NOT NULL)),
    body_storage_rights text NOT NULL DEFAULT 'private_research_only'
        CHECK (body_storage_rights IN ('private_research_only',
                                       'redistribution_permitted',
                                       'metadata_only')),
    disaster_name     text,
    glide_id          text
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_silver_reports_external
    ON silver.flood_reports (source_id, external_report_id);

COMMIT;
