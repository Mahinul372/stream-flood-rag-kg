select rainfall_id, accumulation_mm, rate_mm_per_hr, period_start, period_end
from {{ ref('rainfall_observations') }}
where accumulation_mm < 0
   or rate_mm_per_hr < 0
   or period_end <= period_start
   or (available_at is not null and available_at < period_end)
   or (station_id is not null and matching_method is null)
