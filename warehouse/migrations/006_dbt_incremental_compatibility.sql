-- 006_dbt_incremental_compatibility.sql
-- dbt's Postgres delete+insert incremental strategy inserts every
-- target-table column. PostgreSQL generated columns cannot be named
-- in that INSERT, so the three derived columns become ordinary
-- columns populated by the dbt models with exactly the same
-- expressions that were previously generated. This keeps the
-- migration-created tables authoritative while making the verified
-- dbt build possible; values remain deterministic functions of the
-- source columns in the models.

BEGIN;

ALTER TABLE silver.stations
    ALTER COLUMN geom DROP EXPRESSION IF EXISTS;
ALTER TABLE silver.river_observations
    ALTER COLUMN above_bankfull DROP EXPRESSION IF EXISTS;
ALTER TABLE silver.river_observations
    ALTER COLUMN above_qmed DROP EXPRESSION IF EXISTS;

-- Station snapshots are idempotent by (source_id, source_record_id):
-- a redelivered river event must not create a second snapshot (the
-- consumer already uses ON CONFLICT DO NOTHING, which needs this
-- unique index to bite). Remove any pre-index duplicates first,
-- keeping the earliest ingested copy.
DELETE FROM bronze.station_snapshots_raw
WHERE bronze_record_id IN (
    SELECT bronze_record_id FROM (
        SELECT bronze_record_id,
               row_number() OVER (
                   PARTITION BY source_id, source_record_id
                   ORDER BY ingested_at, bronze_record_id) AS rn
        FROM bronze.station_snapshots_raw
        WHERE source_record_id IS NOT NULL
    ) ranked WHERE rn > 1
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bronze_station_snapshot_source_record
    ON bronze.station_snapshots_raw (source_id, source_record_id)
    WHERE source_record_id IS NOT NULL;

COMMIT;
