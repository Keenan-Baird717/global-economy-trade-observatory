from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import requests
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from pipelines.bronze import stable_hash, write_bronze_json
from pipelines.config import Settings


@dataclass(frozen=True)
class ComtradeTradeRow:
    reporter_iso3: str
    partner_iso3: str
    year: int
    flow: str
    commodity_code: str
    trade_value: float | None
    qty: float | None
    netweight: float | None


@retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=1, max=30))
def _get_json(url: str, params: dict[str, Any]) -> Any:
    r = requests.get(url, params=params, timeout=120)
    r.raise_for_status()
    return r.json()


def fetch_trade(
    settings: Settings,
    *,
    year: int,
    reporter: int,
    partner: int,
    flow: int,
    commodity_code: str = "TOTAL",
    freq: str = "A",
    classification: str = "HS",
) -> dict[str, Any]:
    """
    Uses the widely-seen legacy format:
      {base_url}/{type}/{freq}/{ps}/{r}/{p}/{rg}/{cc}

    Default base_url is configurable via COMTRADE_BASE_URL.
    """
    # Example:
    # https://comtradeapi.worldbank.org/v1/get/C/A/HS?ps=2022&r=840&p=0&rg=2&cc=TOTAL&fmt=json&token=...
    url = f"{settings.comtrade_base_url}/C/{freq}/{classification}"
    params: dict[str, Any] = {
        "ps": year,
        "r": reporter,
        "p": partner,
        "rg": flow,  # 1=imports, 2=exports (legacy)
        "cc": commodity_code,
        "fmt": "json",
    }
    if settings.comtrade_api_key:
        params["token"] = settings.comtrade_api_key

    payload = _get_json(url, params)

    fingerprint = stable_hash(sorted(payload.keys())) if isinstance(payload, dict) else stable_hash(type(payload).__name__)
    params_with_fp = dict(params)
    params_with_fp["schema_fingerprint"] = fingerprint

    write_bronze_json(
        settings=settings,
        source="comtrade",
        endpoint="trade",
        request_params=params_with_fp,
        payload=payload,
    )
    return payload


def normalize_trade_payload(payload: dict[str, Any], *, commodity_code: str, flow_name: str) -> list[ComtradeTradeRow]:
    """
    Normalizes legacy payload shape:
      { "dataset": [ { "rt3ISO": "...", "pt3ISO": "...", "yr": 2022, "TradeValue": ... } ] }
    """
    dataset = payload.get("dataset") or []
    rows: list[ComtradeTradeRow] = []
    for it in dataset:
        reporter_iso3 = it.get("rt3ISO") or it.get("ReporterISO3") or None
        partner_iso3 = it.get("pt3ISO") or it.get("PartnerISO3") or None
        year = it.get("yr") or it.get("Year") or None
        if not reporter_iso3 or not partner_iso3 or year is None:
            continue
        try:
            year_i = int(year)
        except Exception:
            continue
        rows.append(
            ComtradeTradeRow(
                reporter_iso3=str(reporter_iso3),
                partner_iso3=str(partner_iso3),
                year=year_i,
                flow=flow_name,
                commodity_code=commodity_code,
                trade_value=float(it["TradeValue"]) if it.get("TradeValue") is not None else None,
                qty=float(it["qty"]) if it.get("qty") is not None else (float(it["Qty"]) if it.get("Qty") is not None else None),
                netweight=float(it["NetWeight"]) if it.get("NetWeight") is not None else None,
            )
        )
    return rows


def upsert_trade_rows(engine, rows: Iterable[ComtradeTradeRow], *, source_run_id: str | None = None) -> int:
    payload_rows = [
        {
            "reporter_iso3": r.reporter_iso3,
            "partner_iso3": r.partner_iso3,
            "year": r.year,
            "flow": r.flow,
            "commodity_code": r.commodity_code,
            "trade_value": r.trade_value,
            "qty": r.qty,
            "netweight": r.netweight,
            "source_run_id": source_run_id,
        }
        for r in rows
    ]
    if not payload_rows:
        return 0

    stmt = text(
        """
        insert into raw.comtrade_trade
          (reporter_iso3, partner_iso3, year, flow, commodity_code, trade_value, qty, netweight, source_run_id)
        values
          (:reporter_iso3, :partner_iso3, :year, :flow, :commodity_code, :trade_value, :qty, :netweight, :source_run_id)
        on conflict (reporter_iso3, partner_iso3, year, flow, commodity_code) do update set
          trade_value = excluded.trade_value,
          qty = excluded.qty,
          netweight = excluded.netweight,
          retrieved_at = now(),
          source_run_id = excluded.source_run_id
        """
    )
    with engine.begin() as conn:
        conn.execute(stmt, payload_rows)
    return len(payload_rows)


