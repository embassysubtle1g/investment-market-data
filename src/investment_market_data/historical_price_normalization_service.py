from decimal import Decimal, ROUND_HALF_UP, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.models import MarketDataModels, get_default_models


def normalize_historical_prices(
    db: Session,
    symbol: str,
    provider: str = "yahoo_finance",
    models: MarketDataModels | None = None,
) -> dict:
    """
    將來源歷史價格標準化為 as_traded 基準。

    Yahoo Finance 的 split_adjusted 價格：
    - OHLC 乘上後續拆股比例，還原當時股價。
    - Volume 除以後續拆股比例，還原當時成交量。

    不使用 adjusted_close 作為標準化價格。
    """

    models = models or get_default_models()
    AssetListing = models.AssetListing
    AssetExternalID = models.AssetExternalID
    CorporateAction = models.CorporateAction
    HistoricalPrice = models.HistoricalPrice
    HistoricalPriceSource = models.HistoricalPriceSource

    symbol = symbol.strip().upper()

    try:
        listings = db.scalars(
            select(AssetListing)
            .join(
                AssetExternalID,
                AssetExternalID.listing_id == AssetListing.id,
            )
            .where(
                AssetExternalID.provider == provider,
                AssetExternalID.identifier_type == "SYMBOL",
                AssetExternalID.external_id == symbol,
                AssetExternalID.is_active.is_(True),
                AssetListing.is_active.is_(True),
            )
        ).all()

        if len(listings) == 0:
            raise ValueError(f"找不到有效商品 Listing：{symbol}")

        if len(listings) > 1:
            raise ValueError(f"商品代號對應到多筆上市資訊：{symbol}")

        listing = listings[0]

        source_rows = db.scalars(
            select(HistoricalPriceSource)
            .where(
                HistoricalPriceSource.listing_id == listing.id,
                HistoricalPriceSource.provider == provider,
            )
            .order_by(HistoricalPriceSource.trade_date)
        ).all()

        if not source_rows:
            raise ValueError(f"找不到來源歷史價格：{symbol}")

        split_actions = db.scalars(
            select(CorporateAction)
            .where(
                CorporateAction.listing_id == listing.id,
                CorporateAction.provider == provider,
                CorporateAction.action_type.in_(("stock_split", "reverse_split")),
                CorporateAction.is_active.is_(True),
            )
            .order_by(CorporateAction.effective_date)
        ).all()

        split_events = []

        for action in split_actions:
            if action.effective_date is None:
                raise ValueError(f"拆股事件缺少生效日期：{action.id}")

            if action.split_ratio is None or action.split_ratio <= 0:
                raise ValueError(f"拆股比例無效：{action.id}")

            split_events.append(
                (action.effective_date, Decimal(str(action.split_ratio)))
            )

        existing_rows = db.scalars(
            select(HistoricalPrice).where(
                HistoricalPrice.listing_id == listing.id,
            )
        ).all()

        existing_by_date = {row.trade_date: row for row in existing_rows}

        inserted_count = 0
        updated_count = 0
        skipped_rows: list[dict[str, str]] = []

        with localcontext() as ctx:
            ctx.prec = 40

            for source in source_rows:
                if source.price_adjustment_basis != "split_adjusted":
                    raise ValueError(
                        f"{source.trade_date} 價格基準不是 split_adjusted"
                    )

                if source.volume_adjustment_basis != "split_adjusted":
                    raise ValueError(
                        f"{source.trade_date} 成交量基準不是 split_adjusted"
                    )

                if any(
                    value is None
                    for value in (source.open, source.high, source.low, source.close)
                ):
                    skipped_rows.append(
                        {
                            "trade_date": source.trade_date.isoformat(),
                            "reason": "OHLC 資料不完整",
                        }
                    )
                    continue

                open_price = Decimal(str(source.open))
                high_price = Decimal(str(source.high))
                low_price = Decimal(str(source.low))
                close_price = Decimal(str(source.close))

                if min(open_price, high_price, low_price, close_price) <= 0:
                    skipped_rows.append(
                        {
                            "trade_date": source.trade_date.isoformat(),
                            "reason": "出現非正數價格",
                        }
                    )
                    continue

                if (
                    high_price < low_price
                    or not low_price <= open_price <= high_price
                    or not low_price <= close_price <= high_price
                ):
                    skipped_rows.append(
                        {
                            "trade_date": source.trade_date.isoformat(),
                            "reason": "OHLC 數值關係異常",
                        }
                    )
                    continue

                if source.volume is not None and source.volume < 0:
                    skipped_rows.append(
                        {
                            "trade_date": source.trade_date.isoformat(),
                            "reason": "成交量為負數",
                        }
                    )
                    continue

                price_factor = Decimal("1")

                for effective_date, split_ratio in split_events:
                    if effective_date > source.trade_date:
                        price_factor *= split_ratio

                volume_factor = Decimal("1") / price_factor

                normalized_open = open_price * price_factor
                normalized_high = high_price * price_factor
                normalized_low = low_price * price_factor
                normalized_close = close_price * price_factor

                normalized_volume = None
                if source.volume is not None:
                    normalized_volume = int(
                        (Decimal(source.volume) * volume_factor).quantize(
                            Decimal("1"),
                            rounding=ROUND_HALF_UP,
                        )
                    )

                target = existing_by_date.get(source.trade_date)

                if target is None:
                    target = HistoricalPrice(
                        listing_id=listing.id,
                        trade_date=source.trade_date,
                    )
                    db.add(target)
                    inserted_count += 1
                else:
                    updated_count += 1

                target.open = normalized_open
                target.high = normalized_high
                target.low = normalized_low
                target.close = normalized_close
                target.volume = normalized_volume

                target.price_basis = "as_traded"
                target.volume_basis = "as_traded"

                target.price_adjustment_factor = price_factor
                target.volume_adjustment_factor = volume_factor

                target.source_id = source.id
                target.normalization_version = 1

        if inserted_count == 0 and updated_count == 0:
            raise ValueError(f"{symbol} 沒有可標準化的有效歷史價格")

        db.commit()

        return {
            "symbol": symbol,
            "listing_id": listing.id,
            "provider": provider,
            "fetched_count": len(source_rows),
            "inserted_count": inserted_count,
            "updated_count": updated_count,
            "skipped_count": len(skipped_rows),
            "skipped_rows": skipped_rows,
            "split_event_count": len(split_events),
            "normalization_version": 1,
            "status": "success",
        }

    except Exception:
        db.rollback()
        raise
