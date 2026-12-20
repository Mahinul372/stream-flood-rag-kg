{{ config(materialized='incremental', unique_key=['station_id', 'summary_date', 'datum']) }}
-- Daily summary over accepted, non-synthetic observations. summary_date is
-- the UTC date until the source timezone convention is confirmed.
with daily as (
    select
        station_id,
        (observed_at at time zone 'UTC')::date as summary_date,
        datum,
        count(*) as observation_count,
        count(*) filter (where water_level_m is null) as missing_count,
        min(water_level_m) as min_water_level_m,
        max(water_level_m) as max_water_level_m,
        avg(water_level_m)::numeric(8, 3) as mean_water_level_m,
        max(water_level_m - danger_level_m_at_observation) filter (
            where danger_level_datum is not distinct from datum
        ) as max_exceedance_m,
        bool_or(above_danger_level) as any_above_danger
    from {{ ref('river_observations') }}
    where quality_flag <> 'quarantined'
      and ingestion_mode <> 'synthetic_test'
    group by station_id, summary_date, datum
),
rain as (
    select
        station_id,
        (period_end at time zone 'UTC')::date as summary_date,
        sum(accumulation_mm) as rainfall_accumulation_mm,
        min(matching_method) as rainfall_matching_method
    from {{ ref('rainfall_observations') }}
    where station_id is not null
      and ingestion_mode <> 'synthetic_test'
    group by station_id, summary_date
)
select
    d.station_id,
    d.summary_date,
    d.datum,
    d.observation_count,
    d.missing_count,
    d.min_water_level_m,
    d.max_water_level_m,
    d.mean_water_level_m,
    d.max_exceedance_m,
    d.any_above_danger,
    r.rainfall_accumulation_mm,
    r.rainfall_matching_method
from daily d
left join rain r
  on r.station_id = d.station_id and r.summary_date = d.summary_date
