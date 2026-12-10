import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.historical_price_normalization_service import (
    normalize_historical_prices,
)
from investment_market_data.historical_price_sync_service import (
    sync_historical_prices,
)
from investment_market_data.models import Asset, AssetExternalID, AssetListing
from investment_market_data.seed_service import seed_supported_assets
from investment_market_data.sync_service import sync_asset


def _get_sync_enabled_symbols(db: Session) -> list[str]:
    total_listings = db.scalar(select(AssetListing.id).limit(1))
    if total_listings is None:
        seed_supported_assets(db)

    rows = db.scalars(
        select(AssetListing.symbol)
        .join(Asset, Asset.id == AssetListing.asset_id)
        .where(
            Asset.is_active.is_(True),
            AssetListing.is_active.is_(True),
            AssetListing.is_sync_enabled.is_(True),
        )
        .order_by(AssetListing.symbol.asc())
    ).all()
    return [sym.strip().upper() for sym in rows]


def initialize_market_data(
    db: Session,
    symbols: list[str] | None = None,
    period: str = "max",
) -> dict[str, Any]:
    """
    批次同步市場資料。

    執行順序：
    1. 若商品尚未建立外部代碼對應，建立或更新商品資料（已存在則略過以節省 Yahoo API 配額）
    2. 同步歷史價格及公司行動
    3. 標準化歷史價格

    單一商品失敗不影響其他商品，且每次請求間隔 1 秒避免觸發限流。
    """

    target_symbols = (
        [symbol.strip().upper() for symbol in symbols]
        if symbols is not None
        else _get_sync_enabled_symbols(db)
    )

    if not target_symbols:
        raise ValueError("沒有可同步的商品代號")

    if len(target_symbols) != len(set(target_symbols)):
        raise ValueError("商品代號清單有重複項目")

    results = []

    for idx, symbol in enumerate(target_symbols):
        if idx > 0:
            time.sleep(1.0)

        item: dict[str, Any] = {
            "symbol": symbol,
            "status": "failed",
            "steps": {},
            "error": None,
        }

        try:
            existing_ext = db.scalar(
                select(AssetExternalID.id).where(
                    AssetExternalID.provider == "yahoo_finance",
                    AssetExternalID.identifier_type == "SYMBOL",
                    AssetExternalID.external_id == symbol,
                    AssetExternalID.is_active.is_(True),
                )
            )
            if existing_ext is None:
                item["steps"]["asset"] = sync_asset(db, symbol)
            else:
                item["steps"]["asset"] = {"action": "skipped_existing", "symbol": symbol}

            item["steps"]["historical_prices"] = sync_historical_prices(
                db, symbol, period=period
            )
            item["steps"]["normalization"] = normalize_historical_prices(
                db, symbol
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
