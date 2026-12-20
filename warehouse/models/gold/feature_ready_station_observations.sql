-- Feature-ready Severn observations with leakage guards (mirrors
-- migration 004): rainfall antecedents require available_at <= issue
-- time, and next-water-day bankfull/QMED labels aggregate the
-- following water day at the same station/mode. Tidal stations carry
-- in_prediction_scope = false and are excluded from prediction.
select
    o.observation_id,
    o.station_id,
    s.in_prediction_scope,
    o.observed_at as issue_at,
    o.water_day as issue_water_day,
    o.flow_m3s,
    o.water_level_m,
    o.datum,
    o.bankfull_flow_m3s_at_observation,
    o.qmed_flow_m3s_at_observation,
    o.q05_flow_m3s_at_observation,
    case when o.flow_m3s is null
              or o.bankfull_flow_m3s_at_observation is null
         then null
         else o.bankfull_flow_m3s_at_observation - o.flow_m3s
    end as margin_to_bankfull_m3s,
    case when o.flow_m3s is null
              or o.bankfull_flow_m3s_at_observation is null
              or o.bankfull_flow_m3s_at_observation <= 0
         then null
         else o.flow_m3s / o.bankfull_flow_m3s_at_observation
    end as flow_to_bankfull_ratio,
    lag(o.flow_m3s) over w as previous_flow_m3s,
    lag(o.water_level_m) over w as previous_water_level_m,
    lag(o.observed_at) over w as previous_observed_at,
    rain.rainfall_1d_mm,
    rain.rainfall_3d_mm,
    rain.rainfall_7d_mm,
    label.label_water_day,
    label.label_next_water_day_bankfull_exceeded,
    label.label_next_water_day_qmed_exceeded,
    o.ingestion_mode,
    o.timezone_confirmed,
    o.source_id,
    o.source_record_id
from {{ ref('river_observations') }} o
join {{ ref('stations') }} s on s.station_id = o.station_id
left join lateral (
    select
        sum(r.accumulation_mm) filter
            (where r.period_end > o.observed_at - interval '1 day') as rainfall_1d_mm,
        sum(r.accumulation_mm) filter
            (where r.period_end > o.observed_at - interval '3 days') as rainfall_3d_mm,
        sum(r.accumulation_mm) filter
            (where r.period_end > o.observed_at - interval '7 days') as rainfall_7d_mm
    from {{ ref('rainfall_observations') }} r
    where r.station_id = o.station_id
      and r.period_end <= o.observed_at
      and r.available_at is not null
      and r.available_at <= o.observed_at
      and r.ingestion_mode <> 'synthetic_test'
) rain on true
left join lateral (
    select (o.water_day + 1) as label_water_day,
           bool_or(f.above_bankfull) as label_next_water_day_bankfull_exceeded,
           bool_or(f.above_qmed) as label_next_water_day_qmed_exceeded
    from {{ ref('river_observations') }} f
    where f.station_id = o.station_id
      and o.water_day is not null
      and f.water_day = o.water_day + 1
      and f.quality_flag <> 'quarantined'
      and f.ingestion_mode = o.ingestion_mode
) label on true
where o.quality_flag <> 'quarantined'
  and o.ingestion_mode <> 'synthetic_test'
window w as (partition by o.station_id order by o.observed_at)
