{{ config(materialized='view') }}
-- Compatibility model retained at this path: bankfull/QMED/Q05
-- threshold history for River Severn stations. Canonical model:
-- threshold_history. This model simply re-exports it.
select * from {{ ref('threshold_history') }}
