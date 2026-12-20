-- Feature-ready observations with leakage guards (mirrors migration 004):
-- rainfall antecedents require available_at <= issue time, and the 24h label
-- is filled only on an exact t+24h same-mode observation. No tolerance is
-- guessed while cadence/timezone remain unverified.
select
    o.observation_id,
    o.station_id,
    o.observed_at as issue_at,
    o.water_level_m,
    o.datum,
    o.danger_level_m_at_observation,
    case when o.water_level_m is null
              or o.danger_level_m_at_observation is null
              or o.danger_level_datum is distinct from o.datum
         then null
         else o.danger_level_m_at_observation - o.water_level_m
    end as margin_to_danger_m,
    o.trend_3h_m,
    o.change_24h_m,
    lag(o.water_level_m) over w as previous_water_level_m,
    lag(o.observed_at) over w as previous_observed_at,
    rain.rainfall_1d_mm,
    rain.rainfall_3d_mm,
    rain.rainfall_7d_mm,
    label.label_observed_at,
    label.label_24h_danger_exceeded,
    o.ingestion_mode,
    o.timezone_confirmed,
    o.source_id,
    o.source_record_id
from {{ ref('river_observations') }} o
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
    select f.observed_at as label_observed_at,
           f.above_danger_level as label_24h_danger_exceeded
    from {{ ref('river_observations') }} f
    where f.station_id = o.station_id
      and f.observed_at = o.observed_at + interval '24 hours'
      and f.quality_flag <> 'quarantined'
      and f.ingestion_mode = o.ingestion_mode
    limit 1
) label on true
where o.quality_flag <> 'quarantined'
  and o.ingestion_mode <> 'synthetic_test'
window w as (partition by o.station_id, o.datum order by o.observed_at)
