{{ config(unique_key=['source_id', 'external_report_id']) }}
-- Cleaned reports. Jamuna relevance starts unassessed: it is derived from
-- text with stored evidence, never presented as an official source tag.
select
    source_id,
    external_report_id,
    bronze_record_id,
    title,
    source_org,
    canonical_url,
    original_url,
    null::text as language,
    published_at,
    source_created_at,
    source_changed_at,
    ingested_at,
    'unassessed' as jamuna_relevance,
    null::text as relevance_method,
    null::text as relevance_evidence,
    'private_research_only' as body_storage_rights,
    null::text as disaster_name,
    null::text as glide_id
from {{ ref('stg_flood_reports') }}
where title is not null and source_org is not null
