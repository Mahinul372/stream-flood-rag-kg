-- Bronze staging: accepted Severn station snapshots. Snapshot
-- threshold values (bankfull/QMED/Q05, m3/s) are evidence at snapshot
-- time only -- silver.threshold_history stores them dated before any
-- label use. Raw NRFA payloads never enter bronze (restricted
-- redistribution); only derived threshold values with citation do.
select
    bronze_record_id,
    source_id,
    source_record_id,
    nullif(btrim(station_id_raw), '') as station_id,
    nullif(btrim(station_name_raw), '') as station_name,
    nullif(btrim(river_name_raw), '') as river_name,
    nullif(btrim(catchment_raw), '') as catchment,
    nullif(btrim(flood_area_id_raw), '') as flood_area_id,
    nullif(btrim(flood_area_name_raw), '') as flood_area_name,
    nullif(btrim(latitude_raw), '')::double precision as latitude,
    nullif(btrim(longitude_raw), '')::double precision as longitude,
    case lower(btrim(coalesce(is_tidal_raw, '')))
        when 'true' then true
        when 't' then true
        when 'yes' then true
        when 'false' then false
        when 'f' then false
        when 'no' then false
        else null
    end as is_tidal,
    case
        when bankfull_flow_raw is null
          or lower(btrim(bankfull_flow_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(bankfull_flow_raw)::numeric(10, 3)
    end as bankfull_flow_m3s,
    case
        when qmed_flow_raw is null
          or lower(btrim(qmed_flow_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(qmed_flow_raw)::numeric(10, 3)
    end as qmed_flow_m3s,
    case
        when q05_flow_raw is null
          or lower(btrim(q05_flow_raw)) in ('', '-', 'null', 'none', 'n/a')
        then null
        else btrim(q05_flow_raw)::numeric(10, 3)
    end as q05_flow_m3s,
    source_observed_at as snapshot_observed_at,
    ingestion_mode,
    ingested_at
from {{ source('bronze', 'station_snapshots_raw') }}
where processing_status = 'accepted'
