select
  reporter_iso3,
  partner_iso3,
  year,
  flow,
  commodity_code,
  trade_value::numeric as trade_value,
  qty::numeric as qty,
  netweight::numeric as netweight,
  source_run_id,
  retrieved_at
from raw.comtrade_trade


