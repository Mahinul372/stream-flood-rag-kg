-- Live rows cannot be ingested before observation; a row with neither
-- flow nor level must be flagged missing_at_source (never zero-filled).
select observation_id, station_id, observed_at, ingested_at, quality_flag
from {{ ref('river_observations') }}
where (ingestion_mode = 'live' and ingested_at < observed_at)
   or (flow_m3s is null and water_level_m is null
       and quality_flag not in ('missing_at_source', 'quarantined'))
   or ((flow_m3s is not null or water_level_m is not null)
       and quality_flag = 'missing_at_source')
   or flow_m3s < 0
