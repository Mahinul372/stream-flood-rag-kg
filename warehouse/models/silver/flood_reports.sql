{{ config(unique_key=['source_id', 'external_report_id']) }}
-- Cleaned flood warnings/reports. Severn relevance starts unassessed:
-- it is derived by flood-area match or text screening with stored
-- evidence, never presented as an official source tag. Body rights
-- default to metadata_only until the per-source licence is recorded
-- (EA Historic Flood Warnings are OGL; other reports keep publisher
-- rights -- docs/DATA_ACCESS_AND_LICENCES.md).
select
    md5(source_id || ':' || external_report_id)::uuid as report_id,
    source_id,
    external_report_id,
    bronze_record_id,
    title,
    source_org,
    canonical_url,
    original_url,
    null::text as language,
    flood_area_id,
    flood_area_name,
    warning_severity,
    warning_type,
    published_at,
    source_created_at,
    source_changed_at,
    ingested_at,
    'unassessed' as severn_relevance,
    null::text as relevance_method,
    null::text as relevance_evidence,
    'metadata_only' as body_storage_rights
from {{ ref('stg_flood_reports') }}
where title is not null and source_org is not null
