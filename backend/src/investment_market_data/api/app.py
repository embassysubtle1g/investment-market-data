from datetime import date, datetime, timezone
import hmac
import json
import os
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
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
    ExchangeRate,
    HistoricalPrice,
    HistoricalPriceSource,
    SyncJob,
)
from investment_market_data.supported_assets import SUPPORTED_ASSETS
from investment_market_data.sync_service import sync_asset


class DailySyncRequest(BaseModel):
    symbols: list[str] | None = None
    period: str = "5d"


class SyncFxRequest(BaseModel):
    base_currency: str | None = None
    quote_currency: str | None = None
    period: str = "5d"


def verify_sync_key(
    x_sync_key: str | None = Header(default=None, alias="X-Sync-Key"),
) -> None:
    expected = os.getenv("SYNC_API_KEY", "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="伺服器尚未設定 SYNC_API_KEY，已停用公開同步端點",
        )
    if not x_sync_key or not hmac.compare_digest(x_sync_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="無效或缺少 X-Sync-Key",
        )


def _serialize_sync_job(job: SyncJob) -> dict:
    return {
        "job_id": job.job_id,
        "status": job.status,
        "period": job.period,
        "symbols": job.symbols,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "assets": job.assets,
        "fx": job.fx,
        "error": job.error,
    }


def _parse_cors_origins(raw_origins: str) -> list[str]:
    raw = raw_origins.strip()
    if raw.startswith("["):
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(o).strip() for o in parsed if str(o).strip()]
    return [o.strip() for o in raw.split(",") if o.strip()]


def create_app() -> FastAPI:
    app = FastAPI(
        title="Investment Market Data API",
        version="0.2.0",
        description="金融市場資料微服務：提供標準化商品主檔、歷史價格、公司行動與匯率 API",
    )

    raw_origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174",
    )
    allowed_origins = _parse_cors_origins(raw_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=r"https://.*\.app\.github\.dev",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "service": "investment-market-data"}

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

    @app.get("/api/assets")
    def list_assets(
        listing_ids: str | None = Query(default=None),
        symbol: str | None = Query(default=None),
        is_synced: bool | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        stmt = (
            select(AssetListing, Asset)
            .join(Asset, Asset.id == AssetListing.asset_id)
            .order_by(AssetListing.symbol.asc())
        )
        if listing_ids is not None:
            try:
                ids = _parse_csv_ints(listing_ids)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc
            if not ids:
                return {"items": []}
            stmt = stmt.where(AssetListing.id.in_(ids))
        if symbol is not None:
            stmt = stmt.where(func.upper(AssetListing.symbol) == symbol.strip().upper())

        rows = db.execute(stmt).all()
        db_by_symbol: dict[str, dict] = {}
        items: list[dict] = []

        for listing, asset in rows:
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
                "is_primary": listing.is_primary,
                "is_synced": True,
            }
            db_by_symbol[listing.symbol.upper()] = item
            if is_synced is None or is_synced is True:
                items.append(item)

        if listing_ids is None and (is_synced is None or is_synced is False):
            target_sym = symbol.strip().upper() if symbol is not None else None
            for cfg in SUPPORTED_ASSETS.values():
                asset_cfg = cfg["asset"]
                for l_cfg in cfg["listings"]:
                    sym = l_cfg["symbol"].upper()
                    if target_sym and sym != target_sym:
                        continue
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
                                "is_primary": bool(l_cfg.get("is_primary", False)),
                                "is_synced": False,
                            }
                        )

        items.sort(key=lambda x: (not x["is_synced"], x["symbol"]))
        return {"items": items}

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
            )
            .join(
                subq,
                (HistoricalPrice.listing_id == subq.c.listing_id)
                & (HistoricalPrice.trade_date == subq.c.max_date),
            )
            .where(HistoricalPrice.price_basis == "as_traded")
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
        price_basis: str = Query(default="as_traded", pattern="^(as_traded|raw)$"),
        start_date: date | None = Query(default=None),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        try:
            ids = _parse_csv_ints(listing_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc

        target_end = end_date or date.today()
        if not ids:
            return {
                "price_basis": price_basis,
                "start_date": start_date,
                "end_date": target_end,
                "series": {},
            }

        if price_basis == "as_traded":
            stmt = select(
                HistoricalPrice.listing_id,
                HistoricalPrice.trade_date,
                HistoricalPrice.open,
                HistoricalPrice.high,
                HistoricalPrice.low,
                HistoricalPrice.close,
                HistoricalPrice.volume,
            ).where(
                HistoricalPrice.listing_id.in_(ids),
                HistoricalPrice.price_basis == "as_traded",
                HistoricalPrice.trade_date <= target_end,
            )
            if start_date is not None:
                stmt = stmt.where(HistoricalPrice.trade_date >= start_date)
            stmt = stmt.order_by(
                HistoricalPrice.listing_id.asc(),
                HistoricalPrice.trade_date.asc(),
            )
        else:
            stmt = select(
                HistoricalPriceSource.listing_id,
                HistoricalPriceSource.trade_date,
                HistoricalPriceSource.open,
                HistoricalPriceSource.high,
                HistoricalPriceSource.low,
                HistoricalPriceSource.close,
                HistoricalPriceSource.volume,
            ).where(
                HistoricalPriceSource.listing_id.in_(ids),
                HistoricalPriceSource.close.is_not(None),
                HistoricalPriceSource.trade_date <= target_end,
            )
            if start_date is not None:
                stmt = stmt.where(HistoricalPriceSource.trade_date >= start_date)
            stmt = stmt.order_by(
                HistoricalPriceSource.listing_id.asc(),
                HistoricalPriceSource.trade_date.asc(),
            )

        rows = db.execute(stmt).all()
        series: dict[str, list[dict]] = {}
        for r in rows:
            if r.close is None:
                continue
            series.setdefault(str(r.listing_id), []).append(
                {
                    "trade_date": r.trade_date,
                    "open": str(r.open) if r.open is not None else None,
                    "high": str(r.high) if r.high is not None else None,
                    "low": str(r.low) if r.low is not None else None,
                    "close": str(r.close),
                    "volume": r.volume,
                }
            )

        return {
            "price_basis": price_basis,
            "start_date": start_date,
            "end_date": target_end,
            "series": series,
        }

    @app.get("/api/corporate-actions")
    def list_corporate_actions(
        listing_ids: str | None = Query(default=None),
        action_type: str | None = Query(default=None),
        is_active: bool | None = Query(default=None),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        stmt = select(CorporateAction)
        if listing_ids is not None:
            try:
                ids = _parse_csv_ints(listing_ids)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="listing_ids 格式錯誤") from exc
            if not ids:
                return {"items": []}
            stmt = stmt.where(CorporateAction.listing_id.in_(ids))
        if action_type is not None:
            types = [t.strip() for t in action_type.split(",") if t.strip()]
            if types:
                stmt = stmt.where(CorporateAction.action_type.in_(types))
        if is_active is not None:
            stmt = stmt.where(CorporateAction.is_active.is_(is_active))
        if end_date is not None:
            stmt = stmt.where(
                CorporateAction.effective_date.is_not(None),
                CorporateAction.effective_date <= end_date,
            )

        rows = db.scalars(
            stmt.order_by(CorporateAction.effective_date.asc(), CorporateAction.id.asc())
        ).all()

        return {
            "items": [
                {
                    "id": a.id,
                    "listing_id": a.listing_id,
                    "action_type": a.action_type,
                    "effective_date": a.effective_date,
                    "split_ratio": str(a.split_ratio) if a.split_ratio is not None else None,
                    "cash_amount": str(a.cash_amount) if a.cash_amount is not None else None,
                    "currency": a.currency,
                    "is_active": a.is_active,
                }
                for a in rows
            ]
        }

    @app.get("/api/fx/pairs")
    def list_fx_pairs():
        return {
            "items": [
                {"base_currency": base, "quote_currency": quote}
                for base, quote in SUPPORTED_FX_PAIRS
            ]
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
        start_date: date | None = Query(default=None),
        end_date: date | None = Query(default=None),
        db: Session = Depends(get_db),
    ):
        target_date = end_date or date.today()
        target_ccy = to_currency.strip().upper()
        codes = _parse_csv_codes(from_currencies)
        series = get_fx_series_to_currency(
            db,
            codes,
            target_ccy,
            target_date,
            start_date=start_date,
        )
        return {
            "to_currency": target_ccy,
            "start_date": start_date,
            "end_date": target_date,
            "series": series,
        }

    @app.post(
        "/api/sync/daily",
        status_code=status.HTTP_200_OK,
        dependencies=[Depends(verify_sync_key)],
    )
    def trigger_daily_sync(
        payload: DailySyncRequest | None = None,
        db: Session = Depends(get_db),
    ):
        req = payload or DailySyncRequest()
        job_id = f"sync-{uuid4().hex[:12]}"
        job = SyncJob(
            job_id=job_id,
            status="running",
            period=req.period,
            symbols=req.symbols,
            started_at=datetime.now(timezone.utc),
        )
        db.add(job)
        db.commit()

        try:
            asset_result = initialize_market_data(
                db, symbols=req.symbols, period=req.period
            )
            fx_result = initialize_fx_rates(db, period=req.period)

            statuses = {asset_result["status"], fx_result["status"]}
            if statuses == {"success"}:
                overall = "success"
            elif "success" in statuses or "partial_success" in statuses:
                overall = "partial_success"
            else:
                overall = "failed"

            job.status = overall
            job.finished_at = datetime.now(timezone.utc)
            job.assets = asset_result
            job.fx = fx_result
            job.error = None
            db.commit()
            db.refresh(job)
        except Exception as exc:
            db.rollback()
            job = db.scalar(select(SyncJob).where(SyncJob.job_id == job_id)) or job
            job.status = "failed"
            job.finished_at = datetime.now(timezone.utc)
            job.error = str(exc)
            db.add(job)
            db.commit()
            db.refresh(job)

        return _serialize_sync_job(job)

    @app.get(
        "/api/sync/status/{job_id}",
        dependencies=[Depends(verify_sync_key)],
    )
    def get_sync_job_status(job_id: str, db: Session = Depends(get_db)):
        job = db.scalar(select(SyncJob).where(SyncJob.job_id == job_id))
        if job is None:
            raise HTTPException(status_code=404, detail="找不到指定的同步任務")
        return _serialize_sync_job(job)

    @app.post(
        "/api/sync/prices/{symbol}",
        dependencies=[Depends(verify_sync_key)],
    )
    def trigger_sync_prices(
        symbol: str,
        period: str = Query(default="1mo"),
        db: Session = Depends(get_db),
    ):
        try:
            asset_res = sync_asset(db, symbol)
            price_res = sync_historical_prices(db, symbol, period=period)
            norm_res = normalize_historical_prices(db, symbol)
            return {
                "symbol": symbol.strip().upper(),
                "period": period,
                "status": "success",
                "steps": {
                    "asset": asset_res,
                    "historical_prices": price_res,
                    "normalization": norm_res,
                },
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/api/sync/fx",
        dependencies=[Depends(verify_sync_key)],
    )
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
