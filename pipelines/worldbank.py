from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import requests
from sqlalchemy import text
from tenacity import retry, stop_after_attempt, wait_exponential

from pipelines.bronze import stable_hash, write_bronze_json
from pipelines.config import Settings


WORLD_BANK_BASE = "https://api.worldbank.org/v2"


@dataclass(frozen=True)
class WorldBankIndicatorPoint:
    iso3_code: str
    indicator_code: str
    year: int
    value: float | None


@retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=1, max=20))
def _get_json(url: str, params: dict[str, Any]) -> Any:
    r = requests.get(url, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def fetch_countries(settings: Settings) -> list[dict[str, Any]]:
    endpoint = "/country"
    url = f"{WORLD_BANK_BASE}{endpoint}"
    params = {"format": "json", "per_page": 20000}
    payload = _get_json(url, params)

    # payload is [meta, data]
    data = payload[1]
    write_bronze_json(settings=settings, source="worldbank", endpoint="country", request_params=params, payload=payload)
    return data


def upsert_countries(engine, countries: Iterable[dict[str, Any]]) -> int:
    rows = []
    for c in countries:
        rows.append(
            {
                "iso2_code": c.get("iso2Code"),
                "iso3_code": c.get("id"),
                "name": c.get("name"),
                "region": (c.get("region") or {}).get("value"),
                "income_level": (c.get("incomeLevel") or {}).get("value"),
                "lending_type": (c.get("lendingType") or {}).get("value"),
                "capital_city": c.get("capitalCity"),
                "longitude": c.get("longitude"),
                "latitude": c.get("latitude"),
            }
        )
    if not rows:
        return 0

    stmt = text(
        """
        insert into raw.worldbank_countries
          (iso2_code, iso3_code, name, region, income_level, lending_type, capital_city, longitude, latitude)
        values
          (:iso2_code, :iso3_code, :name, :region, :income_level, :lending_type, :capital_city, :longitude, :latitude)
        on conflict (iso2_code) do update set
          iso3_code = excluded.iso3_code,
          name = excluded.name,
          region = excluded.region,
          income_level = excluded.income_level,
          lending_type = excluded.lending_type,
          capital_city = excluded.capital_city,
          longitude = excluded.longitude,
          latitude = excluded.latitude,
          retrieved_at = now()
        """
    )
    with engine.begin() as conn:
        conn.execute(stmt, rows)
    return len(rows)


def fetch_indicator_metadata(settings: Settings, indicator_code: str) -> dict[str, Any]:
    endpoint = f"/indicator/{indicator_code}"
    url = f"{WORLD_BANK_BASE}{endpoint}"
    params = {"format": "json"}
    payload = _get_json(url, params)
    write_bronze_json(
        settings=settings,
        source="worldbank",
        endpoint=f"indicator_{indicator_code}",
        request_params=params,
        payload=payload,
    )
    # payload[1] is a single-item list
    return payload[1][0]


def upsert_indicator_metadata(engine, meta: dict[str, Any], *, attribution: str | None = None, license_name: str | None = None) -> int:
    row = {
        "indicator_code": meta.get("id"),
        "name": meta.get("name"),
        "source_note": meta.get("sourceNote"),
        "source_org": meta.get("sourceOrganization"),
        "topic": (meta.get("topic") or {}).get("value"),
        "unit": meta.get("unit") or None,
        "attribution": attribution,
        "license": license_name,
    }
    stmt = text(
        """
        insert into raw.worldbank_indicators
          (indicator_code, name, source_note, source_org, topic, unit, attribution, license)
        values
          (:indicator_code, :name, :source_note, :source_org, :topic, :unit, :attribution, :license)
        on conflict (indicator_code) do update set
          name = excluded.name,
          source_note = excluded.source_note,
          source_org = excluded.source_org,
          topic = excluded.topic,
          unit = excluded.unit,
          attribution = coalesce(excluded.attribution, raw.worldbank_indicators.attribution),
          license = coalesce(excluded.license, raw.worldbank_indicators.license),
          retrieved_at = now()
        """
    )
    with engine.begin() as conn:
        conn.execute(stmt, row)
    return 1


def fetch_indicator_points(
    settings: Settings, *, indicator_code: str, start_year: int, end_year: int
) -> list[WorldBankIndicatorPoint]:
    endpoint = f"/country/all/indicator/{indicator_code}"
    url = f"{WORLD_BANK_BASE}{endpoint}"
    params = {
        "format": "json",
        "per_page": 20000,
        "date": f"{start_year}:{end_year}",
    }
    payload = _get_json(url, params)

    # Validate shape: expected [metadata, data]
    items: list[dict[str, Any]] | None = None
    if isinstance(payload, list) and len(payload) >= 2 and isinstance(payload[1], list):
        items = payload[1]

    # drift fingerprint: set of keys seen in first N items (or fallback for unexpected payloads)
    if items is not None:
        sample = items[:100]
        fingerprint = stable_hash(sorted({k for it in sample for k in (it or {}).keys()}))
    else:
        # Common failure modes: rate limit message, service error, or unexpected response shape
        fingerprint = stable_hash(
            {
                "unexpected_payload_type": type(payload).__name__,
                "head": payload[:1] if isinstance(payload, list) else None,
            }
        )

    params_with_fp = dict(params)
    params_with_fp["schema_fingerprint"] = fingerprint

    write_bronze_json(
        settings=settings,
        source="worldbank",
        endpoint=f"country_all_indicator_{indicator_code}",
        request_params=params_with_fp,
        payload=payload,
    )

    if items is None:
        # Keep the pipeline resilient: store raw payload and return 0 rows.
        return []

    points: list[WorldBankIndicatorPoint] = []
    for it in items:
        if not it:
            continue
        iso3 = it.get("countryiso3code") or None
        year_raw = it.get("date")
        if not iso3 or not year_raw:
            continue
        try:
            year = int(year_raw)
        except ValueError:
            continue
        v = it.get("value")
        points.append(
            WorldBankIndicatorPoint(
                iso3_code=iso3,
                indicator_code=indicator_code,
                year=year,
                value=float(v) if v is not None else None,
            )
        )
    return points


def upsert_indicator_points(engine, points: Iterable[WorldBankIndicatorPoint], *, source_run_id: str | None = None) -> int:
    rows = [
        {
            "iso3_code": p.iso3_code,
            "indicator_code": p.indicator_code,
            "year": p.year,
            "value": p.value,
            "source_run_id": source_run_id,
        }
        for p in points
    ]
    if not rows:
        return 0

    stmt = text(
        """
        insert into raw.worldbank_indicator_values
          (iso3_code, indicator_code, year, value, source_run_id)
        values
          (:iso3_code, :indicator_code, :year, :value, :source_run_id)
        on conflict (iso3_code, indicator_code, year) do update set
          value = excluded.value,
          retrieved_at = now(),
          source_run_id = excluded.source_run_id
        """
    )
    with engine.begin() as conn:
        conn.execute(stmt, rows)
    return len(rows)


