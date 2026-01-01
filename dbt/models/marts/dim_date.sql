with years as (
  select distinct year from {{ ref('stg_worldbank_indicator_values') }}
  union
  select distinct year from {{ ref('stg_comtrade_trade') }}
)
select
  year,
  (year / 10) * 10 as decade
from years


