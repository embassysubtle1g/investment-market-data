from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import pandas as pd
import yfinance as yf


def _read_fast_info_value(fast_info: Any, *keys: str) -> Any:
    """從 yfinance FastInfo 物件或 dict 安全讀取欄位值。"""

    for key in keys:
        if isinstance(fast_info, dict) and key in fast_info:
            return fast_info[key]
        try:
            value = getattr(fast_info, key)
            if value is not None:
                return value
        except Exception:
            pass
        if hasattr(fast_info, "get"):
            try:
                value = fast_info.get(key)
                if value is not None:
                    return value
            except Exception:
                pass
    return None


def fetch_asset_info(symbol: str) -> dict[str, Any] | None:
    """
    從 Yahoo Finance 取得金融商品資訊。

    優先使用 get_info()；若在雲端環境遭限流或未回傳 symbol，
    改用較輕量的 fast_info（/v8/finance/chart）；若仍無法取得則回傳 None。
    """

    ticker = yf.Ticker(symbol)

    info: dict[str, Any] | None = None
    try:
        raw_info = ticker.get_info()
        if isinstance(raw_info, dict):
            info = raw_info
    except Exception:
        info = None

    if info:
        returned_symbol = info.get("symbol")
        if returned_symbol:
            if returned_symbol.upper() != symbol.upper():
                raise ValueError(
                    f"商品代號不一致：要求 {symbol}，實際回傳 {returned_symbol}"
                )

            return {
                "source": "get_info",
                "symbol": returned_symbol.upper(),
                "name": info.get("longName") or info.get("shortName"),
                "quote_type": info.get("quoteType"),
                "exchange": info.get("exchange"),
                "full_exchange_name": info.get("fullExchangeName"),
                "currency": info.get("currency"),
                "country": info.get("country"),
                "isin": info.get("isin"),
            }

    try:
        fast_info = ticker.fast_info
    except Exception:
        fast_info = None

    if fast_info is not None:
        quote_type = _read_fast_info_value(fast_info, "quote_type", "quoteType")
        exchange = _read_fast_info_value(fast_info, "exchange")
        currency = _read_fast_info_value(fast_info, "currency")

        if any(value is not None for value in (quote_type, exchange, currency)):
            return {
                "source": "fast_info",
                "symbol": symbol.upper(),
                "name": None,
                "quote_type": quote_type,
                "exchange": exchange,
                "full_exchange_name": None,
                "currency": currency,
                "country": None,
                "isin": None,
            }

    return None


def _to_decimal(value: Any) -> Decimal | None:
    """將價格轉成 Decimal，避免使用 float 進行金融計算。"""

    if value is None or pd.isna(value):
        return None

    return Decimal(str(value))


def fetch_historical_data(
    symbol: str,
    period: str = "1mo",
) -> dict[str, Any]:
    """
    從 Yahoo Finance 取得歷史日線價格及公司行動。

    注意：
    auto_adjust=False 不代表 OHLC 一定未經拆股調整。
    本函式只負責取得及整理來源資料，不負責價格標準化。
    """

    ticker = yf.Ticker(symbol)

    history = ticker.history(
        period=period,
        interval="1d",
        auto_adjust=False,
        actions=True,
        repair=False,
    )

    if history.empty:
        raise ValueError(f"Yahoo Finance 沒有回傳歷史價格：{symbol}")

    prices = []

    for trade_date, row in history.iterrows():
        prices.append(
            {
                "trade_date": trade_date.date(),
                "open": _to_decimal(row.get("Open")),
                "high": _to_decimal(row.get("High")),
                "low": _to_decimal(row.get("Low")),
                "close": _to_decimal(row.get("Close")),
                "adjusted_close": _to_decimal(row.get("Adj Close")),
                "volume": (
                    int(row["Volume"]) if pd.notna(row.get("Volume")) else None
                ),
                "raw_data": {
                    "open": float(row["Open"]),
                    "high": float(row["High"]),
                    "low": float(row["Low"]),
                    "close": float(row["Close"]),
                    "adjusted_close": (
                        float(row["Adj Close"])
                        if pd.notna(row.get("Adj Close"))
                        else None
                    ),
                    "volume": (
                        int(row["Volume"]) if pd.notna(row.get("Volume")) else None
                    ),
                },
            }
        )

    actions = []

    for trade_date, row in history.iterrows():
        dividend = row.get("Dividends", 0)
        stock_split = row.get("Stock Splits", 0)

        if pd.notna(dividend) and dividend != 0:
            actions.append(
                {
                    "action_type": "cash_dividend",
                    "effective_date": trade_date.date(),
                    "cash_amount": _to_decimal(dividend),
                }
            )

        if pd.notna(stock_split) and stock_split != 0:
            actions.append(
                {
                    "action_type": "stock_split",
                    "effective_date": trade_date.date(),
                    "split_ratio": _to_decimal(stock_split),
                }
            )

    return {
        "symbol": symbol.upper(),
        "period": period,
        "price_count": len(prices),
        "prices": prices,
        "actions": actions,
    }


def fetch_fx_historical_data(
    base_currency: str,
    quote_currency: str,
    period: str = "1mo",
) -> dict[str, Any]:
    """
    從 Yahoo Finance 取得歷史日線匯率（例如 USDTWD=X）。

    自動跳過缺值或非正數匯率。
    """

    base = base_currency.strip().upper()
    quote = quote_currency.strip().upper()

    if len(base) != 3 or len(quote) != 3:
        raise ValueError("幣別代碼必須為 3 碼 ISO 代碼")

    if base == quote:
        raise ValueError("基準幣別與報價幣別不可相同")

    fx_symbol = f"{base}{quote}=X"
    ticker = yf.Ticker(fx_symbol)

    history = ticker.history(
        period=period,
        interval="1d",
        auto_adjust=False,
        actions=False,
        repair=False,
    )

    if history.empty:
        raise ValueError(f"Yahoo Finance 沒有回傳匯率資料：{fx_symbol}")

    rates = []
    skipped_count = 0

    for trade_date, row in history.iterrows():
        close_rate = _to_decimal(row.get("Close"))
        if close_rate is None or close_rate <= 0:
            skipped_count += 1
            continue

        d = trade_date.date()
        recorded_at = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)

        rates.append(
            {
                "trade_date": d,
                "recorded_at": recorded_at,
                "rate": close_rate,
            }
        )

    return {
        "symbol": fx_symbol,
        "base_currency": base,
        "quote_currency": quote,
        "period": period,
        "rate_count": len(rates),
        "skipped_count": skipped_count,
        "rates": rates,
    }

