-- Latest accepted Severn observation per station; synthetic rows excluded.
select distinct on (o.station_id)
    o.station_id,
    s.station_name,
    s.river_name,
    s.catchment,
    s.flood_area_id,
    s.flood_area_name,
    s.is_tidal,
    s.in_prediction_scope,
    s.latitude,
    s.longitude,
    o.observed_at,
    o.water_day,
    o.flow_m3s,
    o.water_level_m,
    o.datum,
    o.bankfull_flow_m3s_at_observation,
    o.qmed_flow_m3s_at_observation,
    o.q05_flow_m3s_at_observation,
    o.above_bankfull,
    o.above_qmed,
    case when o.flow_m3s is null
              or o.bankfull_flow_m3s_at_observation is null
         then null
         else o.bankfull_flow_m3s_at_observation - o.flow_m3s
    end as margin_to_bankfull_m3s,
    o.ingestion_mode,
    o.quality_flag,
    o.source_id,
    o.source_record_id
from {{ ref('river_observations') }} o
join {{ ref('stations') }} s on s.station_id = o.station_id
where o.quality_flag <> 'quarantined'
  and o.ingestion_mode <> 'synthetic_test'
order by o.station_id, o.observed_at desc, o.ingested_at desc
