{{ config(unique_key=['source_id', 'source_record_id']) }}
-- depends_on: {{ ref('stations') }}
-- Cleaned Severn river observations. Rows without a station id or a
-- parsed observation timestamp cannot enter silver. Threshold columns
-- stay NULL here: joining the threshold in force is the labelling
-- step against silver.threshold_history, not a staging guess.
select
    md5(source_id || ':' || source_record_id)::uuid as observation_id,
    source_id,
    source_record_id,
    bronze_record_id,
    station_id,
    observed_at,
    observed_at_raw as observed_at_original,
    null::text as source_timezone,
    false as timezone_confirmed,
    water_day,
    flow_m3s,
    water_level_m,
    datum,
    null::numeric(10, 3) as bankfull_flow_m3s_at_observation,
    null::numeric(10, 3) as qmed_flow_m3s_at_observation,
    null::numeric(10, 3) as q05_flow_m3s_at_observation,
    case when flow_m3s is null then null else null::boolean end
        as above_bankfull,
    case when flow_m3s is null then null else null::boolean end
        as above_qmed,
    case
        when flow_m3s is null and water_level_m is null then 'missing_at_source'
        when water_level_m is not null and datum = 'unknown' then 'datum_unverified'
        else 'ok'
    end as quality_flag,
    ingestion_mode,
    ingested_at
from {{ ref('stg_river_observations') }}
where station_id is not null and observed_at is not null
