-- Bronze staging: accepted report rows. Publication, aggregator-created and
-- system-ingested timestamps stay separate (audited ReliefWeb semantics).
select
    bronze_record_id,
    source_id,
    coalesce(source_record_id, bronze_record_id::text) as external_report_id,
    nullif(btrim(title_raw), '') as title,
    nullif(btrim(source_org_raw), '') as source_org,
    canonical_url_raw as canonical_url,
    original_url_raw as original_url,
    source_published_at as published_at,
    source_created_at,
    source_changed_at,
    ingested_at
from {{ source('bronze', 'flood_reports_raw') }}
where processing_status = 'accepted'
