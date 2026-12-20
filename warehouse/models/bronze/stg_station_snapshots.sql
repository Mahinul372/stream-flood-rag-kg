-- Bronze staging: accepted station snapshots. Snapshot danger levels are
-- evidence at snapshot time only -- never timeless constants or labels.
-- Coordinates are deliberately absent: none are verified for the station set.
select
    bronze_record_id,
    source_id,
    source_record_id,
    nullif(btrim(station_id_raw), '') as station_id,
    nullif(btrim(station_name_raw), '') as station_name,
    nullif(btrim(river_name_raw), '') as river_name,
    nullif(btrim(district_raw), '') as district,
    nullif(btrim(upazila_raw), '') as upazila,
    case
        when danger_level_raw is null
          or lower(btrim(danger_level_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(danger_level_raw)::numeric(8, 3)
    end as danger_level_m,
    case lower(btrim(coalesce(datum_raw, '')))
        when 'mmsl' then 'mMSL'
        when 'mpwd' then 'mPWD'
        else 'unknown'
    end as datum,
    source_observed_at as snapshot_observed_at,
    ingestion_mode,
    ingested_at
from {{ source('bronze', 'station_snapshots_raw') }}
where processing_status = 'accepted'
