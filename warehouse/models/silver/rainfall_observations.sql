{{ config(unique_key=['source_id', 'source_record_id']) }}
-- Cleaned rainfall. Station matching is a separate, method-labelled step;
-- unmatched grid rows keep station_id NULL (no guessed gauge coordinates).
select
    source_id,
    source_record_id,
    bronze_record_id,
    product_short_name,
    run,
    product_version,
    period_start,
    period_end,
    accumulation_mm,
    rate_mm_per_hr,
    null::numeric(5, 4) as completeness_fraction,
    null::numeric(10, 4) as random_error_mm_per_hr,
    null::numeric(6, 4) as quality_index,
    null::geometry as grid_geom,
    null::double precision as centroid_latitude,
    null::double precision as centroid_longitude,
    null::text as station_id,
    'unmatched_grid' as matching_method,
    available_at,
    ingestion_mode,
    ingested_at
from {{ ref('stg_rainfall') }}
where product_short_name is not null
  and product_version is not null
  and period_start is not null
  and period_end > period_start
  and (accumulation_mm is not null or rate_mm_per_hr is not null)
