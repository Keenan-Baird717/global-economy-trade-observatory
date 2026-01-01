with gdp as (
  select
    iso3_code,
    year,
    value as gdp_usd
  from {{ ref('fact_worldbank_indicator') }}
  where indicator_code = 'NY.GDP.MKTP.CD'
),
co2 as (
  select
    iso3_code,
    year,
    value as co2_per_capita
  from {{ ref('fact_worldbank_indicator') }}
  where indicator_code = 'EN.GHG.CO2.PC.CE.AR5'
),
years as (
  select distinct year from gdp
),
trade as (
  select
    reporter_iso3 as iso3_code,
    year,
    sum(case when flow = 'exports' then trade_value else 0 end) as exports_usd,
    sum(case when flow = 'imports' then trade_value else 0 end) as imports_usd
  from {{ ref('fact_comtrade_trade') }}
  where commodity_code = 'TOTAL'
  group by 1, 2
)
select
  c.country_name as country,
  y.year,
  g.gdp_usd,
  t.exports_usd,
  t.imports_usd,
  case
    when g.gdp_usd is null or g.gdp_usd = 0 then null
    when t.exports_usd is null and t.imports_usd is null then null
    else ((coalesce(t.exports_usd, 0) + coalesce(t.imports_usd, 0)) / g.gdp_usd) * 100
  end as trade_openness_pct,
  co.co2_per_capita
from {{ ref('dim_country') }} c
join years y on true
left join gdp g on g.iso3_code = c.iso3_code and g.year = y.year
left join trade t on t.iso3_code = c.iso3_code and t.year = y.year
left join co2 co on co.iso3_code = c.iso3_code and co.year = y.year
where g.gdp_usd is not null


