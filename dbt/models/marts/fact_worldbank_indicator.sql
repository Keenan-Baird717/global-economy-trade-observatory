select
  iso3_code,
  indicator_code,
  year,
  value,
  source_run_id,
  retrieved_at
from {{ ref('stg_worldbank_indicator_values') }}


