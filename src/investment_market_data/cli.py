import argparse
import json
import os
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from investment_market_data.env import load_dotenv_if_present
from investment_market_data.fx_sync_service import (
    initialize_fx_rates,
    sync_fx_rates,
)
from investment_market_data.historical_price_normalization_service import (
    normalize_historical_prices,
)
from investment_market_data.historical_price_sync_service import (
    sync_historical_prices,
)
from investment_market_data.initialization_service import initialize_market_data
from investment_market_data.lookup_service import lookup_asset
from investment_market_data.seed_service import seed_supported_assets
from investment_market_data.sync_service import sync_asset


def _get_session():
    load_dotenv_if_present()
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("請先設定環境變數 DATABASE_URL（或在 .env 中設定）")

    engine = create_engine(database_url, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, SessionLocal()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="investment-market-data",
        description="金融市場資料獨立執行工具",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="初始化商品主檔與歷史價格")
    init_parser.add_argument("--symbols", nargs="*", default=None)
    init_parser.add_argument("--period", default="max")

    subparsers.add_parser("seed", help="將初始支援商品清單匯入資料庫")

    lookup_parser = subparsers.add_parser("lookup", help="交叉查詢商品主檔建議資料（不寫入資料庫）")
    lookup_parser.add_argument("symbol")

    asset_parser = subparsers.add_parser("sync-asset", help="同步單一商品主檔")
    asset_parser.add_argument("symbol")

    price_parser = subparsers.add_parser("sync-prices", help="同步單一商品歷史價格來源")
    price_parser.add_argument("symbol")
    price_parser.add_argument("--period", default="1mo")

    norm_parser = subparsers.add_parser("normalize", help="標準化單一商品歷史價格")
    norm_parser.add_argument("symbol")
    norm_parser.add_argument("--provider", default="yahoo_finance")

    fx_parser = subparsers.add_parser("sync-fx", help="同步匯率資料")
    fx_parser.add_argument("--base", default=None, help="基準幣別（例如 USD）")
    fx_parser.add_argument("--quote", default=None, help="報價幣別（例如 TWD）")
    fx_parser.add_argument("--period", default="max")

    serve_parser = subparsers.add_parser("serve", help="啟動獨立 Market Data API 伺服器")
    serve_parser.add_argument("--host", default="0.0.0.0")
    serve_parser.add_argument("--port", type=int, default=8001)
    serve_parser.add_argument("--reload", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "investment_market_data.api.app:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0

    if args.command == "lookup":
        print(json.dumps(lookup_asset(args.symbol), ensure_ascii=False, indent=2, default=str))
        return 0

    engine, db = _get_session()
    try:
        if args.command == "init":
            result = initialize_market_data(db, symbols=args.symbols, period=args.period)
        elif args.command == "seed":
            result = seed_supported_assets(db)
        elif args.command == "sync-asset":
            result = sync_asset(db, args.symbol)
        elif args.command == "sync-prices":
            result = sync_historical_prices(db, args.symbol, period=args.period)
        elif args.command == "normalize":
            result = normalize_historical_prices(db, args.symbol, provider=args.provider)
        elif args.command == "sync-fx":
            if args.base and args.quote:
                result = sync_fx_rates(db, args.base, args.quote, period=args.period)
            else:
                result = initialize_fx_rates(db, period=args.period)
        else:
            parser.error(f"未知指令：{args.command}")
            return 2

        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        db.close()
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
