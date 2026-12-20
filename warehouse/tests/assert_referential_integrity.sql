-- Orphans that FKs should already prevent; kept as a dbt-level guard for
-- environments where models are built as views without constraints.
select 'river_observation' as entity, o.observation_id::text as entity_id
from {{ ref('river_observations') }} o
left join {{ ref('stations') }} s on s.station_id = o.station_id
where s.station_id is null
union all
select 'danger_level', d.danger_level_id::text
from {{ ref('danger_level_history') }} d
left join {{ ref('stations') }} s on s.station_id = d.station_id
where s.station_id is null
union all
select 'rainfall_station', r.rainfall_id::text
from {{ ref('rainfall_observations') }} r
left join {{ ref('stations') }} s on s.station_id = r.station_id
where r.station_id is not null and s.station_id is null
