import os
import time
from typing import Any

import httpx

SEC_TICKERS_EXCHANGE_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
_CACHE_TTL_SECONDS = 3600.0
_CACHE: dict[str, Any] = {
    "fetched_at": 0.0,
    "by_ticker": {},
}

SEC_EXCHANGE_TO_MIC = {
    "NASDAQ": "XNAS",
    "NYSE": "XNYS",
    "NYSE ARCA": "ARCX",
    "NYSE AMERICAN": "XASE",
    "CBOE BZX": "BATS",
    "BATS": "BATS",
}


def _normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper().replace(".", "-")


def _load_sec_ticker_map(timeout: float = 10.0) -> dict[str, dict[str, Any]]:
    now = time.monotonic()
    if _CACHE["by_ticker"] and (now - _CACHE["fetched_at"] < _CACHE_TTL_SECONDS):
        return _CACHE["by_ticker"]

    user_agent = os.getenv(
        "SEC_USER_AGENT",
        "WealthPortalMarketData admin@wealthportal.app",
    )
    with httpx.Client(
        timeout=timeout,
        headers={
            "User-Agent": user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "application/json",
        },
    ) as client:
        resp = client.get(SEC_TICKERS_EXCHANGE_URL)
        resp.raise_for_status()
        payload = resp.json()

    fields = payload.get("fields", [])
    rows = payload.get("data", [])
    idx = {name: i for i, name in enumerate(fields)}

    by_ticker: dict[str, dict[str, Any]] = {}
    for row in rows:
        ticker = row[idx["ticker"]] if "ticker" in idx else None
        if not ticker:
            continue
        cik_raw = row[idx["cik"]] if "cik" in idx else None
        name = row[idx["name"]] if "name" in idx else None
        exchange = row[idx["exchange"]] if "exchange" in idx else None
        cik_str = str(cik_raw).zfill(10) if cik_raw is not None else None
        by_ticker[_normalize_ticker(str(ticker))] = {
            "cik": cik_str,
            "name": name,
            "ticker": str(ticker).upper(),
            "exchange": exchange,
            "exchange_mic": (
                SEC_EXCHANGE_TO_MIC.get(str(exchange).strip().upper())
                if exchange
                else None
            ),
        }

    _CACHE["fetched_at"] = now
    _CACHE["by_ticker"] = by_ticker
    return by_ticker


def lookup_sec_edgar(symbol: str, timeout: float = 10.0) -> dict[str, Any]:
    """依美股代號查詢 SEC EDGAR 官方公司 CIK 與交易所資訊。"""

    normalized = symbol.strip().upper()
    if "." in normalized and not normalized.endswith((".A", ".B", ".C")):
        return {
            "matched": False,
            "skipped": True,
            "reason": "non_us_symbol",
        }

    try:
        ticker_map = _load_sec_ticker_map(timeout=timeout)
        hit = ticker_map.get(_normalize_ticker(normalized))
        if not hit:
            return {"matched": False}
        return {"matched": True, **hit}
    except Exception as exc:
        return {"matched": False, "error": str(exc)}
