-- Derived Severn relevance must carry its method and evidence snippet.
select report_id, external_report_id
from {{ ref('flood_reports') }}
where severn_relevance = 'relevant'
  and (relevance_method is null or relevance_evidence is null)
