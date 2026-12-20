-- Live rows cannot be ingested before observation; missing level must be
-- flagged missing_at_source (never silently zero-filled upstream).
select observation_id, station_id, observed_at, ingested_at, quality_flag
from {{ ref('river_observations') }}
where (ingestion_mode = 'live' and ingested_at < observed_at)
   or (water_level_m is null and quality_flag not in ('missing_at_source', 'quarantined'))
   or (water_level_m is not null and quality_flag = 'missing_at_source')
