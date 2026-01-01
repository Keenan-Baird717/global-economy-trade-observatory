select
  iso3_code,
  indicator_code,
  year,
  value::numeric as value,
  source_run_id,
  retrieved_at
from raw.worldbank_indicator_values


