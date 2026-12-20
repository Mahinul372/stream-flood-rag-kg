{{ config(unique_key=['station_id', 'datum', 'source_id', 'danger_level_m', 'snapshot_observed_at']) }}
-- Snapshot danger levels with unknown effective dates. is_label_grade is
-- always false here: only a verified dated history may supply labels.
select
    station_id,
    danger_level_m,
    datum,
    null::timestamptz as effective_from,
    null::timestamptz as effective_to,
    snapshot_observed_at,
    false as is_label_grade,
    source_id,
    source_record_id,
    bronze_record_id,
    coalesce(source_record_id, bronze_record_id::text) as evidence_ref
from {{ ref('stg_station_snapshots') }}
where station_id is not null and danger_level_m is not null
