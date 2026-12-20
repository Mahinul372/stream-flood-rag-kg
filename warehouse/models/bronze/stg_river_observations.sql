-- Bronze staging: accepted, non-quarantined Severn river rows only.
-- Missing markers (blank/'-') become NULL here and stay NULL downstream;
-- a missing flow or level is never zero.
select
    bronze_record_id,
    source_id,
    coalesce(source_record_id, bronze_record_id::text) as source_record_id,
    nullif(btrim(station_id_raw), '') as station_id,
    case
        when flow_raw is null
          or lower(btrim(flow_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(flow_raw)::numeric(10, 3)
    end as flow_m3s,
    case
        when water_level_raw is null
          or lower(btrim(water_level_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(water_level_raw)::numeric(8, 3)
    end as water_level_m,
    case lower(btrim(coalesce(datum_raw, '')))
        when 'maod' then 'mAOD'
        when 'masd' then 'station_datum'
        when 'station_datum' then 'station_datum'
        when 'local_datum' then 'station_datum'
        else 'unknown'
    end as datum,
    nullif(btrim(water_day_raw), '')::date as water_day,
    observed_at_raw,
    source_observed_at as observed_at,
    ingestion_mode,
    ingested_at
from {{ source('bronze', 'river_observations_raw') }}
where processing_status = 'accepted'
