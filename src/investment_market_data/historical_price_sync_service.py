from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.models import MarketDataModels, get_default_models
from investment_market_data.providers.yahoo_finance import fetch_historical_data

PROVIDER = "yahoo_finance"


def sync_historical_prices(
    db: Session,
    symbol: str,
    period: str = "1mo",
    models: MarketDataModels | None = None,
) -> dict[str, Any]:
    """
    同步單一商品的歷史價格來源資料及公司行動。

    1. 透過 Yahoo Finance 外部代號找到商品上市資訊。
    2. 將來源價格保存至 historical_price_sources。
    3. 將現金股利、股票分割保存至 corporate_actions。
    4. 相同資料已存在時更新，不重複新增。
    5. 不在這個階段寫入 historical_prices。
    """

    models = models or get_default_models()
    AssetListing = models.AssetListing
    AssetExternalID = models.AssetExternalID
    CorporateAction = models.CorporateAction
    HistoricalPriceSource = models.HistoricalPriceSource

    normalized_symbol = symbol.strip().upper()
    if not normalized_symbol:
        raise ValueError("商品代號不可為空")

    statement = (
        select(AssetListing)
        .join(
            AssetExternalID,
            AssetExternalID.listing_id == AssetListing.id,
        )
        .where(
            AssetExternalID.provider == PROVIDER,
            AssetExternalID.identifier_type == "SYMBOL",
            AssetExternalID.external_id == normalized_symbol,
            AssetExternalID.is_active.is_(True),
            AssetListing.is_active.is_(True),
        )
    )

    listings = db.scalars(statement).all()

    if len(listings) == 0:
        raise ValueError(f"資料庫找不到有效的商品上市資訊：{normalized_symbol}")

    if len(listings) > 1:
        raise ValueError(f"商品代號對應到多筆上市資訊：{normalized_symbol}")

    listing = listings[0]

    result = fetch_historical_data(normalized_symbol, period=period)

    inserted_count = 0
    updated_count = 0
    action_inserted_count = 0
    action_updated_count = 0

    fetched_at = datetime.now(timezone.utc)

    try:
        for price in result["prices"]:
            existing = db.scalar(
                select(HistoricalPriceSource).where(
                    HistoricalPriceSource.listing_id == listing.id,
                    HistoricalPriceSource.trade_date == price["trade_date"],
                    HistoricalPriceSource.provider == PROVIDER,
                )
            )

            values = {
                "source_symbol": normalized_symbol,
                "open": price["open"],
                "high": price["high"],
                "low": price["low"],
                "close": price["close"],
                "adjusted_close": price["adjusted_close"],
                "volume": price["volume"],
                "price_adjustment_basis": "split_adjusted",
                "volume_adjustment_basis": "split_adjusted",
                "raw_data": price["raw_data"],
                "fetched_at": fetched_at,
            }

            if existing is None:
                db.add(
                    HistoricalPriceSource(
                        listing_id=listing.id,
                        trade_date=price["trade_date"],
                        provider=PROVIDER,
                        **values,
                    )
                )
                inserted_count += 1
            else:
                for field, value in values.items():
                    setattr(existing, field, value)
                updated_count += 1

        for action in result["actions"]:
            event_date = action["effective_date"]
            action_type = action["action_type"]

            event_id = f"{listing.id}:{action_type}:{event_date.isoformat()}"

            raw_action = {
                "action_type": action_type,
                "effective_date": event_date.isoformat(),
                "cash_amount": (
                    str(action["cash_amount"])
                    if action.get("cash_amount") is not None
                    else None
                ),
                "split_ratio": (
                    str(action["split_ratio"])
                    if action.get("split_ratio") is not None
                    else None
                ),
            }

            existing_action = db.scalar(
                select(CorporateAction).where(
                    CorporateAction.provider == PROVIDER,
                    CorporateAction.provider_event_id == event_id,
                )
            )

            action_values = {
                "listing_id": listing.id,
                "action_type": action_type,
                "effective_date": event_date,
                "cash_amount": action.get("cash_amount"),
                "split_ratio": action.get("split_ratio"),
                "currency": (
                    listing.currency if action_type == "cash_dividend" else None
                ),
                "raw_data": raw_action,
                "is_active": True,
            }

            if existing_action is None:
                db.add(
                    CorporateAction(
                        provider=PROVIDER,
                        provider_event_id=event_id,
                        **action_values,
                    )
                )
                action_inserted_count += 1
            else:
                for field, value in action_values.items():
                    setattr(existing_action, field, value)
                action_updated_count += 1

        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "symbol": normalized_symbol,
        "listing_id": listing.id,
        "provider": PROVIDER,
        "fetched_count": result["price_count"],
        "inserted_count": inserted_count,
        "updated_count": updated_count,
        "action_count": len(result["actions"]),
        "action_inserted_count": action_inserted_count,
        "action_updated_count": action_updated_count,
        "status": "success",
    }
