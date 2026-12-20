{{ config(unique_key=['source_id', 'source_record_id']) }}
-- Cleaned rainfall (EA gauges / NRFA catchment / optional IMERG).
-- Station matching is a separate, method-labelled step; unmatched
-- rows keep station_id NULL.
select
    md5(source_id || ':' || source_record_id)::uuid as rainfall_id,
    source_id,
    source_record_id,
    bronze_record_id,
    source_kind,
    gauge_id,
    catchment_id,
    product_short_name,
    run,
    product_version,
    period_start,
    period_end,
    accumulation_mm,
    rate_mm_per_hr,
    null::numeric(5, 4) as completeness_fraction,
    null::geometry as grid_geom,
    null::double precision as centroid_latitude,
    null::double precision as centroid_longitude,
    null::text as station_id,
    case
        when source_kind = 'nrfa_catchment_rainfall' then 'catchment_areal'
        when source_kind = 'ea_rain_gauge' then 'gauge_point'
        else 'unmatched_grid'
    end as matching_method,
    available_at,
    ingestion_mode,
    ingested_at
from {{ ref('stg_rainfall') }}
where period_start is not null
  and period_end > period_start
  and (accumulation_mm is not null or rate_mm_per_hr is not null)
