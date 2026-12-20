-- Latest accepted observation per station; synthetic rows excluded.
select distinct on (o.station_id)
    o.station_id,
    s.station_name,
    s.river_name,
    s.district,
    s.upazila,
    s.latitude,
    s.longitude,
    o.observed_at,
    o.water_level_m,
    o.datum,
    o.danger_level_m_at_observation,
    o.above_danger_level,
    case when o.water_level_m is null
              or o.danger_level_m_at_observation is null
              or o.danger_level_datum is distinct from o.datum
         then null
         else o.danger_level_m_at_observation - o.water_level_m
    end as margin_to_danger_m,
    o.ingestion_mode,
    o.quality_flag,
    o.source_id,
    o.source_record_id
from {{ ref('river_observations') }} o
join {{ ref('stations') }} s on s.station_id = o.station_id
where o.quality_flag <> 'quarantined'
  and o.ingestion_mode <> 'synthetic_test'
order by o.station_id, o.observed_at desc, o.ingested_at desc
