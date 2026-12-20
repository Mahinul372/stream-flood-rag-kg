-- 003_silver.sql
-- Cleaned, constrained Severn observations. dbt silver models populate
-- these tables incrementally (unique_key merge), so DDL constraints
-- here stay authoritative.
--
-- Honesty rules enforced here:
-- * Study scope is the non-tidal Severn, Montford to Haw Bridge.
--   Stations carry is_tidal / in_prediction_scope flags; the tidal
--   Gloucester-Sharpness reach is excluded from prediction.
-- * Flow thresholds (bankfull / QMED / Q05, m3/s) are a dated history,
--   not station constants. Labels use the threshold in force for the
--   observation's water day, with provenance.
-- * Missing flow/level stays NULL with an explicit quality flag;
--   blank source fields must never become 0.
-- * water_day is the source-defined day label carried verbatim; its
--   definition/timezone convention is recorded from source metadata
--   (source_timezone / timezone_confirmed), never assumed.

BEGIN;

CREATE TABLE IF NOT EXISTS silver.stations (
    station_id            text PRIMARY KEY,  -- stable source id (EA/NRFA reference)
    station_name          text NOT NULL,
    river_name            text,
    catchment             text,
    flood_area_id         text,
    flood_area_name       text,
    is_tidal              boolean,           -- NULL until the reach is classified
    in_prediction_scope   boolean NOT NULL DEFAULT false,
    -- Prediction scope is the non-tidal Montford to Haw Bridge reach.
    CHECK (NOT in_prediction_scope OR is_tidal IS DISTINCT FROM true),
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
    modified_at           timestamptz NOT NULL DEFAULT now(),
    CHECK (last_seen_at IS NULL OR first_seen_at IS NULL OR last_seen_at >= first_seen_at),
    CHECK (modified_at >= created_at)
);
COMMENT ON TABLE silver.stations IS
    'Severn station reference. No seed rows: stations enter only from verified source snapshots.';

CREATE TABLE IF NOT EXISTS silver.threshold_history (
    threshold_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    station_id        text NOT NULL REFERENCES silver.stations (station_id),
    threshold_type    text NOT NULL
        CHECK (threshold_type IN ('bankfull', 'qmed', 'q05')),
    threshold_flow_m3s numeric(10, 3) NOT NULL CHECK (threshold_flow_m3s > 0),
    threshold_unit    text NOT NULL DEFAULT 'm3/s'
        CHECK (threshold_unit = 'm3/s'),
    effective_from    timestamptz,           -- NULL = effective date unknown (snapshot only)
    effective_to      timestamptz,
    snapshot_observed_at timestamptz,        -- when this value was seen in a source document
    -- Only a verified, dated threshold may be used for labelling.
    is_label_grade    boolean NOT NULL DEFAULT false,
    CHECK (NOT is_label_grade OR effective_from IS NOT NULL),
    CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from),
    source_id         text NOT NULL REFERENCES bronze.sources (source_id),
    source_record_id  text,
    bronze_record_id  uuid REFERENCES bronze.station_snapshots_raw (bronze_record_id),
    evidence_ref      text NOT NULL,         -- page/record this value came from
    ingested_at       timestamptz NOT NULL DEFAULT now()
);
-- Same station/type/effective-from from the same source must not duplicate.
CREATE UNIQUE INDEX IF NOT EXISTS uq_threshold_history_event
    ON silver.threshold_history
       (station_id, threshold_type, effective_from, source_id, threshold_flow_m3s)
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
    source_timezone   text,                  -- NULL until confirmed from source metadata
    timezone_confirmed boolean NOT NULL DEFAULT false,
    water_day         date,                  -- source-defined day label, verbatim
    flow_m3s          numeric(10, 3) CHECK (flow_m3s IS NULL OR flow_m3s >= 0),
    water_level_m     numeric(8, 3),         -- NULL = explicitly missing at source
    datum             text NOT NULL DEFAULT 'unknown'
        CHECK (datum IN ('mAOD', 'station_datum', 'unknown')),
    -- Thresholds in force at observation time (m3/s), joined from
    -- silver.threshold_history by the labelling step, with provenance
    -- retained there. NULL = no dated threshold covers this row.
    bankfull_flow_m3s_at_observation numeric(10, 3)
        CHECK (bankfull_flow_m3s_at_observation IS NULL
               OR bankfull_flow_m3s_at_observation > 0),
    qmed_flow_m3s_at_observation numeric(10, 3)
        CHECK (qmed_flow_m3s_at_observation IS NULL
               OR qmed_flow_m3s_at_observation > 0),
    q05_flow_m3s_at_observation numeric(10, 3)
        CHECK (q05_flow_m3s_at_observation IS NULL
               OR q05_flow_m3s_at_observation > 0),
    -- Exceedance is only defined when flow and threshold both exist.
    above_bankfull boolean
        GENERATED ALWAYS AS (
            CASE WHEN flow_m3s IS NULL
                      OR bankfull_flow_m3s_at_observation IS NULL
                 THEN NULL
                 ELSE flow_m3s >= bankfull_flow_m3s_at_observation
            END
        ) STORED,
    above_qmed boolean
        GENERATED ALWAYS AS (
            CASE WHEN flow_m3s IS NULL
                      OR qmed_flow_m3s_at_observation IS NULL
                 THEN NULL
                 ELSE flow_m3s >= qmed_flow_m3s_at_observation
            END
        ) STORED,
    quality_flag      text NOT NULL DEFAULT 'ok'
        CHECK (quality_flag IN ('ok', 'missing_at_source', 'suspect',
                                'datum_unverified', 'timezone_unverified',
                                'quarantined')),
    CHECK ((flow_m3s IS NULL AND water_level_m IS NULL)
               = (quality_flag = 'missing_at_source')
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
-- One accepted value per station/instant/source: revisions must
-- quarantine or supersede explicitly, not silently duplicate.
CREATE UNIQUE INDEX IF NOT EXISTS uq_silver_river_event
    ON silver.river_observations (station_id, observed_at, source_id)
    WHERE quality_flag <> 'quarantined';

CREATE TABLE IF NOT EXISTS silver.rainfall_observations (
    rainfall_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id         text NOT NULL REFERENCES bronze.sources (source_id),
    source_record_id  text NOT NULL,
    bronze_record_id  uuid NOT NULL REFERENCES bronze.rainfall_raw (bronze_record_id),
    -- Severn rainfall: EA rain gauges and NRFA catchment series are the
    -- primary sources; IMERG is an optional ablation input only.
    source_kind       text NOT NULL DEFAULT 'unknown'
        CHECK (source_kind IN ('ea_rain_gauge', 'nrfa_catchment_rainfall',
                               'imerg_satellite', 'other', 'unknown')),
    gauge_id          text,
    catchment_id      text,
    product_short_name text,                 -- e.g. IMERG short name, set at ingest
    run               text
        CHECK (run IS NULL OR run IN ('Early', 'Late', 'Final', 'unknown')),
    product_version   text,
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
    -- Spatial identity: grid geometry and/or a matched station/catchment.
    -- A station match requires a stated method.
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
               ('catchment_areal', 'gauge_point', 'containing_cell',
                'neighbourhood_3x3_mean', 'upstream_basin_areal',
                'station_point', 'unmatched_grid')),
    CHECK (station_id IS NULL OR matching_method IS NOT NULL),
    available_at      timestamptz,           -- latency: usable only after this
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
    source_org        text NOT NULL,         -- original publishing organisation
    canonical_url     text,
    original_url      text,
    language          text,
    flood_area_id     text,                  -- EA flood area, when given
    flood_area_name   text,
    warning_severity  text,                  -- verbatim, for warning records
    warning_type      text,
    published_at      timestamptz,           -- issue/publication time
    source_created_at timestamptz,           -- added to source system, if distinct
    source_changed_at timestamptz,
    ingested_at       timestamptz NOT NULL DEFAULT now(),
    CHECK (source_changed_at IS NULL OR source_created_at IS NULL
           OR source_changed_at >= source_created_at),
    -- Severn relevance is DERIVED (flood-area match or text screening),
    -- never presented as an official source tag.
    severn_relevance  text NOT NULL DEFAULT 'unassessed'
        CHECK (severn_relevance IN ('unassessed', 'relevant', 'not_relevant')),
    relevance_method  text
        CHECK (relevance_method IS NULL OR relevance_method IN
               ('flood_area_match', 'full_text_query', 'manual_screening', 'classifier')),
    relevance_evidence text,                 -- snippet/area showing why it was included
    CHECK (severn_relevance <> 'relevant'
           OR (relevance_method IS NOT NULL AND relevance_evidence IS NOT NULL)),
    -- Rights per source (docs/DATA_ACCESS_AND_LICENCES.md): EA Historic
    -- Flood Warnings are OGL; other reports keep publisher rights.
    body_storage_rights text NOT NULL DEFAULT 'metadata_only'
        CHECK (body_storage_rights IN ('private_research_only',
                                       'redistribution_permitted',
                                       'open_with_attribution',
                                       'metadata_only'))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_silver_reports_external
    ON silver.flood_reports (source_id, external_report_id);

COMMIT;
