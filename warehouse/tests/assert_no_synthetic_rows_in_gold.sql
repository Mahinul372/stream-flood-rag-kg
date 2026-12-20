select station_id, observed_at, ingestion_mode
from {{ ref('station_latest_observation') }}
where ingestion_mode = 'synthetic_test'
union all
select station_id, issue_at, ingestion_mode
from {{ ref('feature_ready_station_observations') }}
where ingestion_mode = 'synthetic_test'
