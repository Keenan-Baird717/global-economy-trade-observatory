select
  indicator_code,
  indicator_name,
  topic,
  unit,
  source_org,
  attribution,
  license
from {{ ref('stg_worldbank_indicators') }}


