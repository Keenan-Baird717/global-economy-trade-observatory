from __future__ import annotations

import argparse
import time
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


def _parse_int_csv(s: str) -> list[int]:
    items = [p.strip() for p in s.split(",") if p.strip()]
    out: list[int] = []
    for it in items:
        try:
            out.append(int(it))
        except Exception as e:
            raise argparse.ArgumentTypeError(f"Invalid integer in list: {it!r}") from e
    return out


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

    if not settings.comtrade_api_key:
        print(
            "Warning: COMTRADE_API_KEY is not set. The current Comtrade endpoint requires a subscription key "
            "(often via the 'Ocp-Apim-Subscription-Key' header), so this request will likely return 401. "
            "Set COMTRADE_API_KEY in config/env.local."
        )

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


def _cmd_comtrade_batch(args: argparse.Namespace) -> None:
    """
    Batch loader for annual trade totals.
    Intended for portfolio-scale loads (e.g., G7 x 2000-2023 x imports/exports).
    """
    settings = get_settings()
    engine = make_engine(settings)
    ensure_schemas(engine)

    if not settings.comtrade_api_key:
        raise SystemExit(
            "COMTRADE_API_KEY is not set. The current Comtrade endpoint requires a subscription key. "
            "Set COMTRADE_API_KEY in config/env.local and retry."
        )

    run_id = str(uuid.uuid4())
    flows = [1, 2] if args.flows == "both" else ([1] if args.flows == "imports" else [2])

    total_rows = 0
    total_requests = 0
    years = list(range(args.start_year, args.end_year + 1))

    for reporter in args.reporters:
        for year in years:
            for flow in flows:
                total_requests += 1
                try:
                    payload = fetch_trade(
                        settings,
                        year=year,
                        reporter=reporter,
                        partner=args.partner,
                        flow=flow,
                        commodity_code=args.commodity,
                        freq="A",
                        classification="HS",
                    )
                    flow_name = "imports" if flow == 1 else "exports"
                    rows = normalize_trade_payload(payload, commodity_code=args.commodity, flow_name=flow_name)
                    n = upsert_trade_rows(engine, rows, source_run_id=run_id)
                    total_rows += n
                    print(
                        f"[{total_requests}] reporter={reporter} year={year} flow={flow_name} "
                        f"commodity={args.commodity} partner={args.partner}: upserted {n}"
                    )
                except Exception as e:
                    print(
                        f"[{total_requests}] reporter={reporter} year={year} flow={'imports' if flow == 1 else 'exports'} "
                        f"commodity={args.commodity} partner={args.partner}: ERROR: {e}"
                    )
                    if not args.continue_on_error:
                        raise

                if args.sleep_seconds > 0:
                    time.sleep(args.sleep_seconds)

    print(f"Comtrade batch complete: requests={total_requests}, rows_upserted={total_rows}")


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
    p3.add_argument(
        "--reporter",
        type=int,
        required=True,
        help="Numeric reporter code (M49 for current UN Comtrade v1; e.g. USA=842)",
    )
    p3.add_argument("--partner", type=int, default=0, help="Numeric partner code (M49; 0=world)")
    p3.add_argument("--flow", type=int, choices=[1, 2], required=True, help="1=imports, 2=exports")
    p3.add_argument("--commodity", default="TOTAL", help="Commodity code, e.g. TOTAL or HS2 like 01")
    p3.set_defaults(func=_cmd_comtrade_total)

    p4 = sub.add_parser("comtrade-batch", help="Batch load Comtrade trade totals (annual, HS, scoped reporters/years)")
    p4.add_argument(
        "--reporters",
        type=_parse_int_csv,
        required=True,
        help="Comma-separated M49 reporter codes (e.g. 842,124,826,250,276,380,392)",
    )
    p4.add_argument("--start-year", type=int, required=True)
    p4.add_argument("--end-year", type=int, required=True)
    p4.add_argument("--partner", type=int, default=0, help="Partner M49 code (0=world)")
    p4.add_argument("--commodity", default="TOTAL", help="Commodity code (default TOTAL)")
    p4.add_argument("--flows", choices=["imports", "exports", "both"], default="both")
    p4.add_argument("--sleep-seconds", type=float, default=2.0, help="Delay between requests to avoid rate limits")
    p4.add_argument("--continue-on-error", action="store_true", help="Keep going if a request fails")
    p4.set_defaults(func=_cmd_comtrade_batch)

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()


