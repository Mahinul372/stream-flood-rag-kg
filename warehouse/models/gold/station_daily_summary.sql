{{ config(materialized='incremental', unique_key=['station_id', 'water_day'], on_schema_change='ignore', incremental_strategy='merge') }}
-- depends_on: {{ ref('stations') }}
-- Water-day summary over accepted, non-synthetic observations. Rows
-- without a source water_day label are excluded rather than bucketed
-- by a guessed timezone convention.
with daily as (
    select
        station_id,
        water_day,
        count(*) as observation_count,
        count(*) filter (where flow_m3s is null and water_level_m is null) as missing_count,
        min(flow_m3s) as min_flow_m3s,
        max(flow_m3s) as max_flow_m3s,
        avg(flow_m3s)::numeric(10, 3) as mean_flow_m3s,
        max(water_level_m) as max_water_level_m,
        max(bankfull_flow_m3s_at_observation) as bankfull_flow_m3s,
        max(qmed_flow_m3s_at_observation) as qmed_flow_m3s,
        bool_or(above_bankfull) as any_above_bankfull,
        bool_or(above_qmed) as any_above_qmed
    from {{ ref('river_observations') }}
    where quality_flag <> 'quarantined'
      and ingestion_mode <> 'synthetic_test'
      and water_day is not null
    group by station_id, water_day
),
rain as (
    select
        station_id,
        (period_end at time zone 'UTC')::date as water_day,
        sum(accumulation_mm) as rainfall_accumulation_mm,
        min(matching_method) as rainfall_matching_method
    from {{ ref('rainfall_observations') }}
    where station_id is not null
      and ingestion_mode <> 'synthetic_test'
    group by station_id, water_day
)
select
    d.station_id,
    d.water_day,
    d.observation_count,
    d.missing_count,
    d.min_flow_m3s,
    d.max_flow_m3s,
    d.mean_flow_m3s,
    d.max_water_level_m,
    d.bankfull_flow_m3s,
    d.qmed_flow_m3s,
    d.any_above_bankfull,
    d.any_above_qmed,
    r.rainfall_accumulation_mm,
    r.rainfall_matching_method,
    now() as computed_at
from daily d
left join rain r
  on r.station_id = d.station_id and r.water_day = d.water_day
