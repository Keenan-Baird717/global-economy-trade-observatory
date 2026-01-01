select
  iso3_code,
  iso2_code,
  country_name,
  region,
  income_level,
  lending_type,
  capital_city
from {{ ref('stg_worldbank_countries') }}
where iso3_code is not null


