select
  reporter_iso3,
  partner_iso3,
  year,
  flow,
  commodity_code,
  trade_value,
  qty,
  netweight,
  source_run_id,
  retrieved_at
from {{ ref('stg_comtrade_trade') }}


