-- Bronze staging: accepted, non-quarantined river rows only.
-- Missing markers ('-', blank) become NULL here and stay NULL downstream.
select
    bronze_record_id,
    source_id,
    coalesce(source_record_id, bronze_record_id::text) as source_record_id,
    nullif(btrim(station_id_raw), '') as station_id,
    case
        when water_level_raw is null
          or lower(btrim(water_level_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(water_level_raw)::numeric(8, 3)
    end as water_level_m,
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
    observed_at_raw,
    source_observed_at as observed_at,
    ingestion_mode,
    ingested_at
from {{ source('bronze', 'river_observations_raw') }}
where processing_status = 'accepted'
