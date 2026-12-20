{{ config(unique_key=['source_id', 'source_record_id']) }}
-- Cleaned river observations. Rows without a station id or a parsed
-- observation timestamp cannot enter silver (timezone must be confirmed
-- before source_observed_at is populated by the parser).
select
    source_id,
    source_record_id,
    bronze_record_id,
    station_id,
    observed_at,
    observed_at_raw as observed_at_original,
    null::text as source_timezone,
    false as timezone_confirmed,
    water_level_m,
    datum,
    danger_level_m as danger_level_m_at_observation,
    datum as danger_level_datum,
    null::numeric(8, 3) as trend_3h_m,
    null::numeric(8, 3) as change_24h_m,
    case
        when water_level_m is null then 'missing_at_source'
        when datum = 'unknown' then 'datum_unverified'
        else 'ok'
    end as quality_flag,
    ingestion_mode,
    ingested_at
from {{ ref('stg_river_observations') }}
where station_id is not null and observed_at is not null
