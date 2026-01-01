from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import random
import time
import requests
from requests import Response
from sqlalchemy import text
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import HTTPError, Timeout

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


def _get_json(url: str, params: dict[str, Any], *, headers: dict[str, str] | None = None) -> Any:
    """
    HTTP GET with backoff.

    - Retries transient network failures.
    - Retries 429 (rate limit) and respects Retry-After when present.
    - Retries 5xx.
    - Does NOT retry 4xx other than 429.
    """
    max_attempts = 10
    last_exc: BaseException | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            r: Response = requests.get(url, params=params, headers=headers, timeout=120)

            # Rate limit: respect Retry-After if provided
            if r.status_code == 429:
                retry_after = r.headers.get("Retry-After") or r.headers.get("retry-after")
                try:
                    sleep_s = float(retry_after) if retry_after is not None else None
                except Exception:
                    sleep_s = None
                if sleep_s is None:
                    # exponential backoff capped
                    sleep_s = min(2**attempt, 120)
                # jitter helps avoid thundering herd
                sleep_s = sleep_s + random.uniform(0.0, 1.0)
                last_exc = HTTPError(f"429 Too Many Requests (attempt {attempt}/{max_attempts})", response=r)
                if attempt >= max_attempts:
                    r.raise_for_status()
                time.sleep(sleep_s)
                continue

            r.raise_for_status()
            return r.json()

        except (RequestsConnectionError, Timeout) as e:
            last_exc = e
            if attempt >= max_attempts:
                raise
            sleep_s = min(2**attempt, 30) + random.uniform(0.0, 1.0)
            time.sleep(sleep_s)
            continue
        except HTTPError as e:
            last_exc = e
            status = getattr(e.response, "status_code", None)
            if isinstance(status, int) and status >= 500:
                if attempt >= max_attempts:
                    raise
                sleep_s = min(2**attempt, 60) + random.uniform(0.0, 1.0)
                time.sleep(sleep_s)
                continue
            # other 4xx (auth/config) should fail fast
            raise

    # Should be unreachable, but keep mypy/happy path safe
    raise RuntimeError(f"Failed to fetch JSON after {max_attempts} attempts") from last_exc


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
    Fetches trade data from UN Comtrade.

    The API has multiple "legacy" shapes in the wild. This project supports:
    - New UN gateway: https://comtradeapi.un.org/data/v1/get (expects params like reporterCode/period/partnerCode/flowCode/cmdCode)
    - Older legacy hosts (override COMTRADE_BASE_URL): typically accept ps/r/p/rg/cc and return {"dataset": [...]}
    """
    url = f"{settings.comtrade_base_url}/C/{freq}/{classification}"
    params: dict[str, Any]

    # New UN gateway parameter names
    if "comtradeapi.un.org" in settings.comtrade_base_url and "/data/v1/get" in settings.comtrade_base_url:
        flow_code = "M" if flow == 1 else "X"  # Imports/Exports
        params = {
            "period": str(year),
            "reporterCode": str(reporter),
            "partnerCode": str(partner),
            # For stable year-level totals, explicitly collapse secondary partner + mode of transport.
            # Without these, some reporters return many rows broken down by partner2/mot even for cmdCode=TOTAL.
            "partner2Code": "0",
            "motCode": "0",
            "flowCode": flow_code,
            "cmdCode": commodity_code,
            "includeDesc": "true",
            # Keep response compact/consistent
            "format": "JSON",
            # Prevent accidental huge payloads (defaults can return 100k rows)
            "max": "500",
            "offset": "0",
        }
    else:
        # Legacy parameter names (seen on older hosts)
        params = {
            "ps": year,
            "r": reporter,
            "p": partner,
            "rg": flow,  # 1=imports, 2=exports (legacy)
            "cc": commodity_code,
            "fmt": "json",
        }
    headers: dict[str, str] | None = None
    if settings.comtrade_api_key:
        # Newer UN Comtrade API gateway expects an Azure APIM subscription key.
        headers = {"Ocp-Apim-Subscription-Key": settings.comtrade_api_key}
        # Avoid putting secrets into query params (they can leak via logs/stack traces).

    payload = _get_json(url, params, headers=headers)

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
    Normalizes common payload shapes into `ComtradeTradeRow`.

    Supported shapes:
    - Legacy: { "dataset": [ { "rt3ISO": "...", "pt3ISO": "...", "yr": 2022, "TradeValue": ... } ] }
    - New UN gateway: { "data": [ { "reporterISO": "USA", "partnerISO": "WLD", "period": "2022", "primaryValue": ... } ], ... }
    """
    dataset = payload.get("dataset") or payload.get("data") or []
    rows: list[ComtradeTradeRow] = []
    for it in dataset:
        reporter_iso3 = (
            it.get("rt3ISO")
            or it.get("ReporterISO3")
            or it.get("reporterISO")
            or it.get("reporterISO3")
            or None
        )
        partner_iso3 = (
            it.get("pt3ISO")
            or it.get("PartnerISO3")
            or it.get("partnerISO")
            or it.get("partnerISO3")
            or None
        )
        # Some responses omit partner ISO (esp. world totals); fall back to world code when possible.
        if not partner_iso3 and (it.get("partnerCode") == 0 or it.get("partnerCode") == "0"):
            partner_iso3 = "W00"
        year = it.get("yr") or it.get("Year") or it.get("period") or it.get("refYear") or None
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
                commodity_code=str(it.get("cmdCode") or commodity_code),
                trade_value=(
                    float(it["TradeValue"])
                    if it.get("TradeValue") is not None
                    else (float(it["primaryValue"]) if it.get("primaryValue") is not None else None)
                ),
                qty=float(it["qty"])
                if it.get("qty") is not None
                else (float(it["Qty"]) if it.get("Qty") is not None else (float(it["altQty"]) if it.get("altQty") is not None else None)),
                netweight=float(it["NetWeight"])
                if it.get("NetWeight") is not None
                else (float(it["netWgt"]) if it.get("netWgt") is not None else None),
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


