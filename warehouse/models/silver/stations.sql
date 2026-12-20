{{ config(unique_key='station_id', merge_exclude_columns=['created_at']) }}
-- Latest snapshot identity per Severn station. Coordinates enter only
-- from the provenanced snapshot record itself. Prediction scope is
-- the non-tidal Montford to Haw Bridge reach: tidal stations (the
-- Gloucester-Sharpness reach) are flagged out of scope here, and a
-- station whose tidal status is unknown stays out of scope until
-- classified.
with ranked as (
    select
        *,
        row_number() over (
            partition by station_id
            order by snapshot_observed_at desc nulls last, ingested_at desc
        ) as rn,
        min(snapshot_observed_at) over (partition by station_id) as first_seen_at,
        max(snapshot_observed_at) over (partition by station_id) as last_seen_at
    from {{ ref('stg_station_snapshots') }}
    where station_id is not null and station_name is not null
)
select
    station_id,
    station_name,
    river_name,
    catchment,
    flood_area_id,
    flood_area_name,
    is_tidal,
    (is_tidal is false) as in_prediction_scope,
    latitude,
    longitude,
    case when latitude is not null then source_id end as coordinate_source_id,
    case when latitude is not null
         then 'station snapshot record ' || bronze_record_id::text
    end as coordinate_evidence,
    null::timestamptz as coordinate_verified_at,
    case when latitude is null then null
         else ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    end as geom,
    source_id,
    first_seen_at,
    last_seen_at,
    now() as created_at,
    now() as modified_at
from ranked
where rn = 1
