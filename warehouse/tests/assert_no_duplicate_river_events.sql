-- Duplicate accepted station/instant/source/datum events.
select station_id, observed_at, source_id, datum, count(*) as n
from {{ ref('river_observations') }}
where quality_flag <> 'quarantined'
group by station_id, observed_at, source_id, datum
having count(*) > 1
