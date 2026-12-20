{{ config(unique_key=['station_id', 'threshold_type', 'source_id', 'threshold_flow_m3s', 'snapshot_observed_at']) }}
-- depends_on: {{ ref('stations') }}
-- Bankfull/QMED/Q05 threshold snapshots (m3/s) expanded into dated
-- history rows. is_label_grade is always false here: only a verified
-- threshold with a known effective-from date may supply labels, and
-- that promotion is a separate, evidence-backed step.
with snapshots as (
    select * from {{ ref('stg_station_snapshots') }}
    where station_id is not null
)
select
    md5(station_id || ':' || 'bankfull' || ':' || source_id || ':' ||
        bankfull_flow_m3s::text || ':' || coalesce(snapshot_observed_at::text, ''))::uuid
        as threshold_id,
    station_id,
    'bankfull' as threshold_type,
    bankfull_flow_m3s as threshold_flow_m3s,
    'm3/s' as threshold_unit,
    null::timestamptz as effective_from,
    null::timestamptz as effective_to,
    snapshot_observed_at,
    false as is_label_grade,
    source_id,
    source_record_id,
    bronze_record_id,
    coalesce(source_record_id, bronze_record_id::text) as evidence_ref,
    ingested_at
from snapshots
where bankfull_flow_m3s is not null
union all
select
    md5(station_id || ':' || 'qmed' || ':' || source_id || ':' ||
        qmed_flow_m3s::text || ':' || coalesce(snapshot_observed_at::text, ''))::uuid
        as threshold_id,
    station_id,
    'qmed' as threshold_type,
    qmed_flow_m3s as threshold_flow_m3s,
    'm3/s' as threshold_unit,
    null::timestamptz as effective_from,
    null::timestamptz as effective_to,
    snapshot_observed_at,
    false as is_label_grade,
    source_id,
    source_record_id,
    bronze_record_id,
    coalesce(source_record_id, bronze_record_id::text) as evidence_ref,
    ingested_at
from snapshots
where qmed_flow_m3s is not null
union all
select
    md5(station_id || ':' || 'q05' || ':' || source_id || ':' ||
        q05_flow_m3s::text || ':' || coalesce(snapshot_observed_at::text, ''))::uuid
        as threshold_id,
    station_id,
    'q05' as threshold_type,
    q05_flow_m3s as threshold_flow_m3s,
    'm3/s' as threshold_unit,
    null::timestamptz as effective_from,
    null::timestamptz as effective_to,
    snapshot_observed_at,
    false as is_label_grade,
    source_id,
    source_record_id,
    bronze_record_id,
    coalesce(source_record_id, bronze_record_id::text) as evidence_ref,
    ingested_at
from snapshots
where q05_flow_m3s is not null
