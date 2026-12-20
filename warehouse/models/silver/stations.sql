{{ config(unique_key='station_id') }}
-- Latest snapshot identity per station. Coordinates stay NULL until a
-- verified, provenanced coordinate source is reconciled by station id.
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
    null::text as division,
    district,
    upazila,
    null::text as union_name,
    null::double precision as latitude,
    null::double precision as longitude,
    null::text as coordinate_source_id,
    null::text as coordinate_evidence,
    null::timestamptz as coordinate_verified_at,
    source_id,
    first_seen_at,
    last_seen_at
from ranked
where rn = 1
