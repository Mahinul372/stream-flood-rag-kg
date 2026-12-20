select 'river' as stream, source_id, source_record_id, count(*) as n
from {{ ref('river_observations') }}
group by source_id, source_record_id having count(*) > 1
union all
select 'rainfall', source_id, source_record_id, count(*)
from {{ ref('rainfall_observations') }}
group by source_id, source_record_id having count(*) > 1
union all
select 'report', source_id, external_report_id, count(*)
from {{ ref('flood_reports') }}
group by source_id, external_report_id having count(*) > 1
