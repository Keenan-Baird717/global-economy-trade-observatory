from __future__ import annotations

import subprocess
import sys
import uuid

from prefect import flow, task

from pipelines.config import get_settings
from pipelines.db import ensure_schemas, make_engine
from pipelines.worldbank import (
    fetch_countries,
    fetch_indicator_metadata,
    fetch_indicator_points,
    upsert_countries,
    upsert_indicator_metadata,
    upsert_indicator_points,
)


@task(retries=2, retry_delay_seconds=10)
def ingest_worldbank_countries() -> int:
    settings = get_settings()
    engine = make_engine(settings)
    ensure_schemas(engine)
    countries = fetch_countries(settings)
    return upsert_countries(engine, countries)


@task(retries=2, retry_delay_seconds=10)
def ingest_worldbank_indicators(indicators: list[str], start_year: int, end_year: int) -> int:
    settings = get_settings()
    engine = make_engine(settings)
    ensure_schemas(engine)

    run_id = str(uuid.uuid4())
    total = 0
    for code in indicators:
        meta = fetch_indicator_metadata(settings, code)
        upsert_indicator_metadata(engine, meta)
        points = fetch_indicator_points(settings, indicator_code=code, start_year=start_year, end_year=end_year)
        total += upsert_indicator_points(engine, points, source_run_id=run_id)
    return total


@task
def run_dbt_build() -> None:
    # Call dbt as a subprocess to keep this repo simple and portable.
    cmd = ["dbt", "build"]
    proc = subprocess.run(cmd, cwd="dbt", capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    proc.check_returncode()


@flow(name="global-economy-trade-observatory")
def main_flow(
    indicators: list[str] = ["NY.GDP.MKTP.CD", "EN.GHG.CO2.PC.CE.AR5"],
    start_year: int = 2000,
    end_year: int = 2023,
) -> None:
    ingest_worldbank_countries()
    ingest_worldbank_indicators(indicators, start_year, end_year)
    run_dbt_build()


if __name__ == "__main__":
    main_flow()


