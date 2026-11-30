from typing import Any

from sqlalchemy.orm import Session

from investment_market_data.historical_price_normalization_service import (
    normalize_historical_prices,
)
from investment_market_data.historical_price_sync_service import (
    sync_historical_prices,
)
from investment_market_data.models import MarketDataModels, get_default_models
from investment_market_data.supported_assets import SUPPORTED_ASSETS
from investment_market_data.sync_service import sync_asset


def initialize_market_data(
    db: Session,
    symbols: list[str] | None = None,
    period: str = "max",
    models: MarketDataModels | None = None,
) -> dict[str, Any]:
    """
    初始化市場資料。

    執行順序：
    1. 依照系統設定建立或更新商品資料
    2. 同步完整歷史價格及公司行動
    3. 標準化歷史價格

    單一商品失敗不影響其他商品。
    """

    models = models or get_default_models()

    target_symbols = (
        [symbol.strip().upper() for symbol in symbols]
        if symbols is not None
        else [
            listing["symbol"].upper()
            for asset in SUPPORTED_ASSETS.values()
            for listing in asset["listings"]
        ]
    )

    if not target_symbols:
        raise ValueError("沒有可初始化的商品代號")

    if len(target_symbols) != len(set(target_symbols)):
        raise ValueError("商品代號清單有重複項目")

    results = []

    for symbol in target_symbols:
        item: dict[str, Any] = {
            "symbol": symbol,
            "status": "failed",
            "steps": {},
            "error": None,
        }

        try:
            item["steps"]["asset"] = sync_asset(db, symbol, models=models)
            item["steps"]["historical_prices"] = sync_historical_prices(
                db, symbol, period=period, models=models
            )
            item["steps"]["normalization"] = normalize_historical_prices(
                db, symbol, models=models
            )
            item["status"] = "success"

        except Exception as exc:
            db.rollback()
            item["error"] = str(exc)

        results.append(item)

    success_count = sum(1 for item in results if item["status"] == "success")
    failed_count = len(results) - success_count

    return {
        "status": (
            "success"
            if failed_count == 0
            else "partial_success"
            if success_count > 0
            else "failed"
        ),
        "total": len(results),
        "success_count": success_count,
        "failed_count": failed_count,
        "period": period,
        "results": results,
    }
