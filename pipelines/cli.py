from __future__ import annotations

import argparse
import uuid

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
from pipelines.comtrade import fetch_trade, normalize_trade_payload, upsert_trade_rows


def _cmd_wb_countries(args: argparse.Namespace) -> None:
    settings = get_settings()
    engine = make_engine(settings)
    ensure_schemas(engine)

    countries = fetch_countries(settings)
    n = upsert_countries(engine, countries)
    print(f"Upserted {n} World Bank countries into raw.worldbank_countries")


def _cmd_wb_indicators(args: argparse.Namespace) -> None:
    settings = get_settings()
    engine = make_engine(settings)
    ensure_schemas(engine)

    run_id = str(uuid.uuid4())
    indicators = [s.strip() for s in args.indicators.split(",") if s.strip()]
    for code in indicators:
        meta = fetch_indicator_metadata(settings, code)
        upsert_indicator_metadata(engine, meta)

        points = fetch_indicator_points(settings, indicator_code=code, start_year=args.start_year, end_year=args.end_year)
        n = upsert_indicator_points(engine, points, source_run_id=run_id)
        print(f"{code}: upserted {n} rows into raw.worldbank_indicator_values")


def _cmd_comtrade_total(args: argparse.Namespace) -> None:
    settings = get_settings()
    engine = make_engine(settings)
    ensure_schemas(engine)

    run_id = str(uuid.uuid4())

    payload = fetch_trade(
        settings,
        year=args.year,
        reporter=args.reporter,
        partner=args.partner,
        flow=args.flow,
        commodity_code=args.commodity,
        freq="A",
        classification="HS",
    )
    flow_name = "imports" if args.flow == 1 else "exports" if args.flow == 2 else str(args.flow)
    rows = normalize_trade_payload(payload, commodity_code=args.commodity, flow_name=flow_name)
    n = upsert_trade_rows(engine, rows, source_run_id=run_id)
    print(f"Comtrade: upserted {n} rows into raw.comtrade_trade")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pipelines")
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("wb-countries", help="Ingest World Bank country metadata")
    p1.set_defaults(func=_cmd_wb_countries)

    p2 = sub.add_parser("wb-indicators", help="Ingest World Bank indicator series for all countries")
    p2.add_argument("--indicators", required=True, help="Comma-separated indicator codes")
    p2.add_argument("--start-year", type=int, required=True)
    p2.add_argument("--end-year", type=int, required=True)
    p2.set_defaults(func=_cmd_wb_indicators)

    p3 = sub.add_parser("comtrade-trade", help="Fetch Comtrade trade payload (scoped) and load to Postgres")
    p3.add_argument("--year", type=int, required=True)
    p3.add_argument("--reporter", type=int, required=True, help="Numeric reporter code (legacy API)")
    p3.add_argument("--partner", type=int, default=0, help="Numeric partner code (0=world)")
    p3.add_argument("--flow", type=int, choices=[1, 2], required=True, help="1=imports, 2=exports (legacy)")
    p3.add_argument("--commodity", default="TOTAL", help="Commodity code, e.g. TOTAL or HS2 like 01")
    p3.set_defaults(func=_cmd_comtrade_total)

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()


