-- Prediction scope is the non-tidal Montford to Haw Bridge reach: a
-- tidal station (Gloucester-Sharpness) must never be in scope.
select station_id, station_name, is_tidal, in_prediction_scope
from {{ ref('stations') }}
where in_prediction_scope
  and is_tidal is distinct from false
