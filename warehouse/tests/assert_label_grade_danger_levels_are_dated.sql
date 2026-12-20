-- A danger level may supply labels only if dated and in a known datum.
select danger_level_id, station_id, datum, effective_from
from {{ ref('danger_level_history') }}
where is_label_grade
  and (effective_from is null or datum = 'unknown')
