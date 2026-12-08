import os
from datetime import date

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from investment_market_data.api.database import get_db
from investment_market_data.api.fx_queries import (
    _parse_csv_codes,
    _parse_csv_ints,
    get_fx_series_to_currency,
    resolve_fx_rate_on_or_before,
)
from investment_market_data.fx_sync_service import (
    SUPPORTED_FX_PAIRS,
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
from investment_market_data.models import (
    Asset,
    AssetListing,
    CorporateAction,
    DataProvider,
    ExchangeRate,
    HistoricalPrice,
    HistoricalPriceSource,
)
from investment_market_data.supported_assets import SUPPORTED_ASSETS
from investment_market_data.sync_service import sync_asset


class InitializeRequest(BaseModel):
    symbols: list[str] | None = None
    period: str = "max"


class SyncFxRequest(BaseModel):
    base_currency: str | None = None
    quote_currency: str | None = None
    period: str = "max"


def create_app() -> FastAPI:
    app = FastAPI(
        title="Investment Market Data API",
        version="0.1.0",
        description="金融市場資料管理後台與行情服務 API",
    )

    raw_origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174",
    )
    allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=r"https://.*\.app\.github\.dev",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/watermark")
    def get_watermark(db: Session = Depends(get_db)):
        latest_price_date = db.scalar(
            select(func.max(HistoricalPrice.trade_date)).where(
                HistoricalPrice.price_basis == "as_traded"
            )
        )
        price_row_count = (
            db.scalar(
                select(func.count())
                .select_from(HistoricalPrice)
                .where(HistoricalPrice.price_basis == "as_traded")
            )
            or 0
        )
        latest_fx_at = db.scalar(select(func.max(ExchangeRate.recorded_at)))
        fx_row_count = db.scalar(select(func.count()).select_from(ExchangeRate)) or 0
        splits_count = (
            db.scalar(
                select(func.count())
                .select_from(CorporateAction)
                .where(
                    CorporateAction.is_active.is_(True),
                    CorporateAction.action_type.in_(["stock_split", "reverse_split"]),
                )
            )
            or 0
        )

        return {
            "latest_price_date": latest_price_date,
            "price_row_count": price_row_count,
            "latest_fx_date": latest_fx_at.date() if latest_fx_at else None,
            "fx_row_count": fx_row_count,
            "splits_count": splits_count,
        }

    @app.get("/api/overview")
    def get_overview(db: Session = Depends(get_db)):
        asset_count = db.scalar(select(func.count()).select_from(Asset)) or 0
        listing_count = db.scalar(select(func.count()).select_from(AssetListing)) or 0
        provider_count = db.scalar(select(func.count()).select_from(DataProvider)) or 0
        price_count = (
            db.scalar(
                select(func.count())
                .select_from(HistoricalPrice)
                .where(HistoricalPrice.price_basis == "as_traded")
            )
            or 0
        )
        raw_price_count = (
            db.scalar(select(func.count()).select_from(HistoricalPriceSource)) or 0
        )
        action_count = db.scalar(select(func.count()).select_from(CorporateAction)) or 0
        fx_count = db.scalar(select(func.count()).select_from(ExchangeRate)) or 0
        latest_price_date = db.scalar(
            select(func.max(HistoricalPrice.trade_date)).where(
                HistoricalPrice.price_basis == "as_traded"
            )
        )
        latest_fx_at = db.scalar(select(func.max(ExchangeRate.recorded_at)))

        return {
            "asset_count": asset_count,
            "listing_count": listing_count,
            "provider_count": provider_count,
            "price_count": price_count,
            "raw_price_count": raw_price_count,
            "corporate_action_count": action_count,
            "fx_count": fx_count,
            "latest_price_date": latest_price_date,
            "latest_fx_date": latest_fx_at.date() if latest_fx_at else None,
            "supported_asset_count": len(SUPPORTED_ASSETS),
            "supported_fx_pair_count": len(SUPPORTED_FX_PAIRS),
        }

    @app.get("/api/assets")
    def list_assets(db: Session = Depends(get_db)):
        rows = db.execute(
            select(AssetListing, Asset)
            .join(Asset, Asset.id == AssetListing.asset_id)
            .order_by(AssetListing.symbol.asc())
        ).all()

        latest_prices: dict[int, tuple[date, str]] = {}
        price_counts: dict[int, int] = {}
        if rows:
            listing_ids = [listing.id for listing, _ in rows]
            agg_rows = db.execute(
                select(
                    HistoricalPrice.listing_id,
                    func.max(HistoricalPrice.trade_date).label("max_date"),
                    func.count(HistoricalPrice.id).label("cnt"),
                )
                .where(
                    HistoricalPrice.listing_id.in_(listing_ids),
                    HistoricalPrice.price_basis == "as_traded",
                )
                .group_by(HistoricalPrice.listing_id)
            ).all()

            max_dates = {r.listing_id: r.max_date for r in agg_rows if r.max_date}
            price_counts = {r.listing_id: r.cnt for r in agg_rows}

            if max_dates:
                latest_rows = db.execute(
                    select(
                        HistoricalPrice.listing_id,
                        HistoricalPrice.trade_date,
                        HistoricalPrice.close,
                    ).where(
                        HistoricalPrice.listing_id.in_(list(max_dates.keys())),
                        HistoricalPrice.price_basis == "as_traded",
                    )
                ).all()
                for lr in latest_rows:
                    if lr.trade_date == max_dates.get(lr.listing_id):
                        latest_prices[lr.listing_id] = (lr.trade_date, str(lr.close))

        db_by_symbol: dict[str, dict] = {}
        items: list[dict] = []
        for listing, asset in rows:
            latest_info = latest_prices.get(listing.id)
            item = {
                "listing_id": listing.id,
                "asset_id": asset.id,
                "symbol": listing.symbol,
                "name": asset.name,
                "asset_type": asset.asset_type,
                "security_type": asset.security_type,
                "exchange_mic": listing.exchange_mic,
                "currency": listing.currency,
                "isin": asset.isin,
                "country_code": asset.country_code,
                "is_synced": True,
                "price_count": price_counts.get(listing.id, 0),
                "latest_trade_date": latest_info[0] if latest_info else None,
                "latest_close": latest_info[1] if latest_info else None,
            }
            db_by_symbol[listing.symbol.upper()] = item
            items.append(item)

        # 補上 SUPPORTED_ASSETS 中尚未同步進資料庫的商品
        for cfg in SUPPORTED_ASSETS.values():
            asset_cfg = cfg["asset"]
            for l_cfg in cfg["listings"]:
                sym = l_cfg["symbol"].upper()
                if sym not in db_by_symbol:
                    items.append(
                        {
                            "listing_id": None,
                            "asset_id": None,
                            "symbol": l_cfg["symbol"],
                            "name": asset_cfg["name"],
                            "asset_type": asset_cfg["asset_type"],
                            "security_type": asset_cfg["security_type"],
                            "exchange_mic": l_cfg["exchange_mic"],
                            "currency": l_cfg["currency"],
                            "isin": asset_cfg.get("isin"),
                            "country_code": asset_cfg.get("country_code"),
                            "is_synced": False,
                            "price_count": 0,
                            "latest_trade_date": None,
                            "latest_close": None,
                        }
                    )

        items.sort(key=lambda x: (not x["is_synced"], x["symbol"]))
        return {"items": items}

    @app.get("/api/assets/{listing_id}/prices")
    def get_listing_prices(
        listing_id: int,
        price_basis: str = Query(default="as_traded", pattern="^(as_traded|raw)$"),
        start_date: date | None = Query(default=None),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        row = db.execute(
            select(AssetListing, Asset)
            .join(Asset, Asset.id == AssetListing.asset_id)
            .where(AssetListing.id == listing_id)
        ).first()
        if not row:
            raise HTTPException(status_code=404, detail="找不到指定的商品掛牌紀錄")

        listing, asset = row

        if price_basis == "as_traded":
            stmt = select(HistoricalPrice).where(
                HistoricalPrice.listing_id == listing_id,
                HistoricalPrice.price_basis == "as_traded",
            )
            if start_date:
                stmt = stmt.where(HistoricalPrice.trade_date >= start_date)
            if end_date:
                stmt = stmt.where(HistoricalPrice.trade_date <= end_date)
            stmt = stmt.order_by(HistoricalPrice.trade_date.asc())
            price_rows = db.scalars(stmt).all()
            points = [
                {
                    "trade_date": p.trade_date,
                    "open": str(p.open) if p.open is not None else None,
                    "high": str(p.high) if p.high is not None else None,
                    "low": str(p.low) if p.low is not None else None,
                    "close": str(p.close),
                    "volume": p.volume,
                }
                for p in price_rows
            ]
        else:
            stmt = select(HistoricalPriceSource).where(
                HistoricalPriceSource.listing_id == listing_id,
                HistoricalPriceSource.close.is_not(None),
            )
            if start_date:
                stmt = stmt.where(HistoricalPriceSource.trade_date >= start_date)
            if end_date:
                stmt = stmt.where(HistoricalPriceSource.trade_date <= end_date)
            stmt = stmt.order_by(HistoricalPriceSource.trade_date.asc())
            raw_rows = db.scalars(stmt).all()
            points = [
                {
                    "trade_date": p.trade_date,
                    "open": str(p.open) if p.open is not None else None,
                    "high": str(p.high) if p.high is not None else None,
                    "low": str(p.low) if p.low is not None else None,
                    "close": str(p.close),
                    "volume": p.volume,
                }
                for p in raw_rows
            ]

        actions = db.scalars(
            select(CorporateAction)
            .where(CorporateAction.listing_id == listing_id)
            .order_by(CorporateAction.effective_date.desc())
        ).all()

        return {
            "listing_id": listing.id,
            "symbol": listing.symbol,
            "name": asset.name,
            "currency": listing.currency,
            "exchange_mic": listing.exchange_mic,
            "price_basis": price_basis,
            "points": points,
            "corporate_actions": [
                {
                    "id": a.id,
                    "action_type": a.action_type,
                    "effective_date": a.effective_date,
                    "split_ratio": str(a.split_ratio) if a.split_ratio is not None else None,
                    "is_active": a.is_active,
                }
                for a in actions
            ],
        }

    @app.get("/api/assets/listings")
    def get_listings_by_ids(
        listing_ids: str = Query(default=""),
        db: Session = Depends(get_db),
    ):
        try:
            ids = _parse_csv_ints(listing_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc

        if not ids:
            return {"items": []}

        rows = db.execute(
            select(AssetListing, Asset)
            .join(Asset, Asset.id == AssetListing.asset_id)
            .where(AssetListing.id.in_(ids))
            .order_by(AssetListing.id.asc())
        ).all()

        return {
            "items": [
                {
                    "listing_id": listing.id,
                    "asset_id": asset.id,
                    "symbol": listing.symbol,
                    "name": asset.name,
                    "asset_type": asset.asset_type,
                    "security_type": asset.security_type,
                    "exchange_mic": listing.exchange_mic,
                    "currency": listing.currency,
                    "isin": asset.isin,
                    "country_code": asset.country_code,
                }
                for listing, asset in rows
            ]
        }

    @app.get("/api/assets/resolve")
    def resolve_asset_by_symbol(
        symbol: str = Query(min_length=1),
        db: Session = Depends(get_db),
    ):
        clean_symbol = symbol.strip().upper()
        row = db.execute(
            select(AssetListing, Asset)
            .join(Asset, Asset.id == AssetListing.asset_id)
            .where(func.upper(AssetListing.symbol) == clean_symbol)
            .order_by(AssetListing.is_primary.desc(), AssetListing.id.asc())
        ).first()
        if not row:
            raise HTTPException(status_code=404, detail=f"找不到商品代號 {clean_symbol}")

        listing, asset = row
        return {
            "listing_id": listing.id,
            "asset_id": asset.id,
            "symbol": listing.symbol,
            "name": asset.name,
            "asset_type": asset.asset_type,
            "security_type": asset.security_type,
            "exchange_mic": listing.exchange_mic,
            "currency": listing.currency,
            "isin": asset.isin,
            "country_code": asset.country_code,
        }

    @app.get("/api/prices/latest")
    def get_latest_prices_batch(
        listing_ids: str = Query(default=""),
        as_of_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        try:
            ids = _parse_csv_ints(listing_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc

        target_date = as_of_date or date.today()
        if not ids:
            return {"as_of_date": target_date, "prices": {}}

        subq = (
            select(
                HistoricalPrice.listing_id,
                func.max(HistoricalPrice.trade_date).label("max_date"),
            )
            .where(
                HistoricalPrice.listing_id.in_(ids),
                HistoricalPrice.price_basis == "as_traded",
                HistoricalPrice.trade_date <= target_date,
            )
            .group_by(HistoricalPrice.listing_id)
            .subquery()
        )

        rows = db.execute(
            select(
                HistoricalPrice.listing_id,
                HistoricalPrice.trade_date,
                HistoricalPrice.close,
            ).join(
                subq,
                (HistoricalPrice.listing_id == subq.c.listing_id)
                & (HistoricalPrice.trade_date == subq.c.max_date),
            ).where(HistoricalPrice.price_basis == "as_traded")
        ).all()

        return {
            "as_of_date": target_date,
            "prices": {
                str(r.listing_id): {
                    "trade_date": r.trade_date,
                    "close": str(r.close),
                }
                for r in rows
            },
        }

    @app.get("/api/prices/series")
    def get_price_series_batch(
        listing_ids: str = Query(default=""),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        try:
            ids = _parse_csv_ints(listing_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc

        target_date = end_date or date.today()
        if not ids:
            return {"end_date": target_date, "series": {}}

        rows = db.execute(
            select(
                HistoricalPrice.listing_id,
                HistoricalPrice.trade_date,
                HistoricalPrice.close,
            )
            .where(
                HistoricalPrice.listing_id.in_(ids),
                HistoricalPrice.price_basis == "as_traded",
                HistoricalPrice.trade_date <= target_date,
            )
            .order_by(HistoricalPrice.listing_id.asc(), HistoricalPrice.trade_date.asc())
        ).all()

        series: dict[str, list[dict]] = {}
        for r in rows:
            if r.close is not None:
                series.setdefault(str(r.listing_id), []).append(
                    {"trade_date": r.trade_date, "close": str(r.close)}
                )

        return {"end_date": target_date, "series": series}

    @app.get("/api/corporate-actions/splits")
    def get_active_splits_batch(
        listing_ids: str = Query(default=""),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        try:
            ids = _parse_csv_ints(listing_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc

        target_date = end_date or date.today()
        if not ids:
            return {"end_date": target_date, "items": []}

        rows = db.scalars(
            select(CorporateAction)
            .where(
                CorporateAction.listing_id.in_(ids),
                CorporateAction.is_active.is_(True),
                CorporateAction.action_type.in_(["stock_split", "reverse_split"]),
                CorporateAction.effective_date.is_not(None),
                CorporateAction.effective_date <= target_date,
            )
            .order_by(CorporateAction.effective_date.asc(), CorporateAction.id.asc())
        ).all()

        return {
            "end_date": target_date,
            "items": [
                {
                    "id": a.id,
                    "listing_id": a.listing_id,
                    "action_type": a.action_type,
                    "effective_date": a.effective_date,
                    "split_ratio": str(a.split_ratio) if a.split_ratio is not None else None,
                    "is_active": a.is_active,
                }
                for a in rows
            ],
        }

    @app.get("/api/corporate-actions")
    def list_corporate_actions(db: Session = Depends(get_db)):
        rows = db.execute(
            select(CorporateAction, AssetListing.symbol, Asset.name)
            .join(AssetListing, AssetListing.id == CorporateAction.listing_id)
            .join(Asset, Asset.id == AssetListing.asset_id)
            .order_by(CorporateAction.effective_date.desc(), CorporateAction.id.desc())
        ).all()

        return {
            "items": [
                {
                    "id": a.id,
                    "listing_id": a.listing_id,
                    "symbol": symbol,
                    "asset_name": asset_name,
                    "action_type": a.action_type,
                    "effective_date": a.effective_date,
                    "split_ratio": str(a.split_ratio) if a.split_ratio is not None else None,
                    "is_active": a.is_active,
                }
                for a, symbol, asset_name in rows
            ]
        }

    @app.get("/api/fx/pairs")
    def list_fx_pairs(db: Session = Depends(get_db)):
        rows = db.execute(
            select(
                ExchangeRate.base_currency,
                ExchangeRate.quote_currency,
                func.count(ExchangeRate.id).label("cnt"),
                func.max(ExchangeRate.recorded_at).label("max_at"),
            )
            .group_by(ExchangeRate.base_currency, ExchangeRate.quote_currency)
            .order_by(ExchangeRate.base_currency.asc(), ExchangeRate.quote_currency.asc())
        ).all()

        pair_map: dict[tuple[str, str], dict] = {}
        for r in rows:
            latest_rate = db.scalar(
                select(ExchangeRate.rate).where(
                    ExchangeRate.base_currency == r.base_currency,
                    ExchangeRate.quote_currency == r.quote_currency,
                    ExchangeRate.recorded_at == r.max_at,
                )
            )
            pair_map[(r.base_currency, r.quote_currency)] = {
                "base_currency": r.base_currency,
                "quote_currency": r.quote_currency,
                "count": r.cnt,
                "latest_date": r.max_at.date() if r.max_at else None,
                "latest_rate": str(latest_rate) if latest_rate is not None else None,
            }

        for base, quote in SUPPORTED_FX_PAIRS:
            if (base, quote) not in pair_map:
                pair_map[(base, quote)] = {
                    "base_currency": base,
                    "quote_currency": quote,
                    "count": 0,
                    "latest_date": None,
                    "latest_rate": None,
                }

        return {"items": list(pair_map.values())}

    @app.get("/api/fx/rate")
    def get_single_fx_rate(
        from_currency: str = Query(min_length=3, max_length=3),
        to_currency: str = Query(min_length=3, max_length=3),
        as_of_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        target_date = as_of_date or date.today()
        resolved = resolve_fx_rate_on_or_before(
            db, from_currency, to_currency, target_date
        )
        if resolved is None:
            raise HTTPException(
                status_code=404,
                detail=f"找不到 {from_currency.upper()}/{to_currency.upper()} 截至 {target_date} 的匯率",
            )
        rate_val, recorded_date = resolved
        return {
            "from_currency": from_currency.strip().upper(),
            "to_currency": to_currency.strip().upper(),
            "as_of_date": target_date,
            "recorded_date": recorded_date,
            "rate": str(rate_val),
        }

    @app.get("/api/fx/rates")
    def get_batch_fx_rates(
        from_currencies: str = Query(default=""),
        to_currency: str = Query(min_length=3, max_length=3),
        as_of_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        target_date = as_of_date or date.today()
        target_ccy = to_currency.strip().upper()
        codes = _parse_csv_codes(from_currencies)
        rates: dict[str, str] = {}
        for code in codes:
            resolved = resolve_fx_rate_on_or_before(db, code, target_ccy, target_date)
            if resolved is not None:
                rates[code] = str(resolved[0])
        return {
            "to_currency": target_ccy,
            "as_of_date": target_date,
            "rates": rates,
        }

    @app.get("/api/fx/series")
    def get_batch_fx_series(
        from_currencies: str = Query(default=""),
        to_currency: str = Query(min_length=3, max_length=3),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        target_date = end_date or date.today()
        target_ccy = to_currency.strip().upper()
        codes = _parse_csv_codes(from_currencies)
        series = get_fx_series_to_currency(db, codes, target_ccy, target_date)
        return {
            "to_currency": target_ccy,
            "end_date": target_date,
            "series": series,
        }

    @app.get("/api/fx")
    def get_fx_rates(
        base_currency: str = Query(min_length=3, max_length=3),
        quote_currency: str = Query(min_length=3, max_length=3),
        start_date: date | None = Query(default=None),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        base = base_currency.strip().upper()
        quote = quote_currency.strip().upper()

        stmt = select(ExchangeRate).where(
            ExchangeRate.base_currency == base,
            ExchangeRate.quote_currency == quote,
        )
        rows = db.scalars(stmt.order_by(ExchangeRate.recorded_at.asc())).all()

        points = []
        for row in rows:
            d = row.recorded_at.date()
            if start_date and d < start_date:
                continue
            if end_date and d > end_date:
                continue
            points.append(
                {
                    "trade_date": d,
                    "rate": str(row.rate),
                    "rate_type": row.rate_type,
                    "frequency": row.frequency,
                }
            )

        return {
            "base_currency": base,
            "quote_currency": quote,
            "points": points,
        }

    @app.post("/api/sync/initialize")
    def trigger_initialize(
        payload: InitializeRequest | None = None,
        db: Session = Depends(get_db),
    ):
        req = payload or InitializeRequest()
        try:
            return initialize_market_data(db, symbols=req.symbols, period=req.period)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sync/assets/{symbol}")
    def trigger_sync_asset(symbol: str, db: Session = Depends(get_db)):
        try:
            return sync_asset(db, symbol)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sync/prices/{symbol}")
    def trigger_sync_prices(
        symbol: str,
        period: str = Query(default="1mo"),
        db: Session = Depends(get_db),
    ):
        try:
            return sync_historical_prices(db, symbol, period=period)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sync/normalize/{symbol}")
    def trigger_normalize_prices(
        symbol: str,
        provider: str = Query(default="yahoo_finance"),
        db: Session = Depends(get_db),
    ):
        try:
            return normalize_historical_prices(db, symbol, provider=provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sync/fx")
    def trigger_sync_fx(
        payload: SyncFxRequest | None = None,
        db: Session = Depends(get_db),
    ):
        req = payload or SyncFxRequest()
        try:
            if req.base_currency and req.quote_currency:
                return sync_fx_rates(
                    db,
                    req.base_currency,
                    req.quote_currency,
                    period=req.period,
                )
            return initialize_fx_rates(db, period=req.period)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app


app = create_app()
