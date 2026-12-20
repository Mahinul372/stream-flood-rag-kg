-- Bronze staging: accepted rainfall rows. Period bounds must be emitted by
-- the parser as ISO-8601 with an explicit offset; no timezone is assumed.
select
    bronze_record_id,
    source_id,
    coalesce(source_record_id, bronze_record_id::text) as source_record_id,
    nullif(btrim(product_short_name_raw), '') as product_short_name,
    case initcap(btrim(coalesce(run_raw, '')))
        when 'Early' then 'Early'
        when 'Late' then 'Late'
        when 'Final' then 'Final'
        else 'unknown'
    end as run,
    nullif(btrim(product_version_raw), '') as product_version,
    period_start_raw::timestamptz as period_start,
    period_end_raw::timestamptz as period_end,
    nullif(btrim(accumulation_mm_raw), '')::numeric(10, 4) as accumulation_mm,
    nullif(btrim(rate_mm_per_hr_raw), '')::numeric(10, 4) as rate_mm_per_hr,
    source_available_at as available_at,
    ingestion_mode,
    ingested_at
from {{ source('bronze', 'rainfall_raw') }}
where processing_status = 'accepted'
