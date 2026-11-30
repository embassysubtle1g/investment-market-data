from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.models import MarketDataModels, get_default_models
from investment_market_data.providers.yahoo_finance import fetch_fx_historical_data

PROVIDER_CODE = "yahoo_finance"

SUPPORTED_FX_PAIRS: list[tuple[str, str]] = [
    ("USD", "TWD"),
    ("EUR", "USD"),
    ("USD", "JPY"),
    ("EUR", "TWD"),
    ("JPY", "TWD"),
]


def ensure_data_provider(
    db: Session,
    *,
    code: str = PROVIDER_CODE,
    display_name: str = "Yahoo Finance",
    data_type: str = "market_data",
    website_url: str = "https://finance.yahoo.com",
    models: MarketDataModels | None = None,
) -> Any:
    """確保外部資料供應商主檔存在，若不存在則建立。"""

    models = models or get_default_models()
    DataProvider = models.DataProvider

    provider = db.scalar(
        select(DataProvider).where(DataProvider.code == code)
    )

    if provider is None:
        provider = DataProvider(
            code=code,
            display_name=display_name,
            data_type=data_type,
            website_url=website_url,
            is_active=True,
        )
        db.add(provider)
        db.flush()

    return provider


def sync_fx_rates(
    db: Session,
    base_currency: str,
    quote_currency: str,
    period: str = "max",
    models: MarketDataModels | None = None,
) -> dict[str, Any]:
    """
    同步單一幣別對的歷史日線匯率至 exchange_rates（不重複寫入）。
    """

    models = models or get_default_models()
    ExchangeRate = models.ExchangeRate

    base = base_currency.strip().upper()
    quote = quote_currency.strip().upper()

    result = fetch_fx_historical_data(base, quote, period=period)

    if not result["rates"]:
        raise ValueError(f"{base}/{quote} 沒有可寫入的有效匯率資料")

    inserted_count = 0
    updated_count = 0

    try:
        provider = ensure_data_provider(db, models=models)

        existing_rows = db.scalars(
            select(ExchangeRate).where(
                ExchangeRate.data_provider_id == provider.id,
                ExchangeRate.base_currency == base,
                ExchangeRate.quote_currency == quote,
                ExchangeRate.rate_type == "mid",
                ExchangeRate.frequency == "daily",
            )
        ).all()

        existing_by_time = {row.recorded_at: row for row in existing_rows}

        for item in result["rates"]:
            recorded_at = item["recorded_at"]
            existing = existing_by_time.get(recorded_at)

            if existing is None:
                db.add(
                    ExchangeRate(
                        base_currency=base,
                        quote_currency=quote,
                        rate=item["rate"],
                        rate_type="mid",
                        frequency="daily",
                        recorded_at=recorded_at,
                        data_provider_id=provider.id,
                    )
                )
                inserted_count += 1
            else:
                if existing.rate != item["rate"]:
                    existing.rate = item["rate"]
                    updated_count += 1

        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "pair": f"{base}/{quote}",
        "provider": PROVIDER_CODE,
        "fetched_count": result["rate_count"],
        "skipped_count": result["skipped_count"],
        "inserted_count": inserted_count,
        "updated_count": updated_count,
        "status": "success",
    }


def initialize_fx_rates(
    db: Session,
    pairs: list[tuple[str, str]] | None = None,
    period: str = "max",
    models: MarketDataModels | None = None,
) -> dict[str, Any]:
    """批次初始化預設或指定的幣別對歷史匯率（單一幣別對失敗不影響其餘）。"""

    target_pairs = pairs if pairs is not None else SUPPORTED_FX_PAIRS
    if not target_pairs:
        raise ValueError("沒有可同步的幣別對")

    results = []
    for base, quote in target_pairs:
        item: dict[str, Any] = {
            "pair": f"{base.upper()}/{quote.upper()}",
            "status": "failed",
            "result": None,
            "error": None,
        }
        try:
            item["result"] = sync_fx_rates(
                db, base, quote, period=period, models=models
            )
            item["status"] = "success"
        except Exception as exc:
            db.rollback()
            item["error"] = str(exc)

        results.append(item)

    success_count = sum(1 for r in results if r["status"] == "success")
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
