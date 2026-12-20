-- A bankfull/QMED/Q05 threshold may supply labels only if dated and
-- positive; snapshot thresholds are never label-grade.
select threshold_id, station_id, threshold_type, effective_from
from {{ ref('threshold_history') }}
where is_label_grade
  and (effective_from is null or threshold_flow_m3s <= 0)
