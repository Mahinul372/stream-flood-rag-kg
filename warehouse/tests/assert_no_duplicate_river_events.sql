-- Duplicate accepted station/instant/source events.
select station_id, observed_at, source_id, count(*) as n
from {{ ref('river_observations') }}
where quality_flag <> 'quarantined'
group by station_id, observed_at, source_id
having count(*) > 1
