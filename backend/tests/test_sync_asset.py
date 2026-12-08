import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from investment_market_data.models import MarketDataBase
from investment_market_data.providers import yahoo_finance
from investment_market_data.sync_service import sync_asset


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:")
    MarketDataBase.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, SessionLocal()


class _FakeTicker:
    def __init__(self, info=None, info_exc=None, fast_info=None, fast_info_exc=None):
        self._info = info
        self._info_exc = info_exc
        self._fast_info = fast_info
        self._fast_info_exc = fast_info_exc

    def get_info(self):
        if self._info_exc is not None:
            raise self._info_exc
        return self._info

    @property
    def fast_info(self):
        if self._fast_info_exc is not None:
            raise self._fast_info_exc
        return self._fast_info


def test_fetch_asset_info_uses_get_info_when_available(monkeypatch):
    fake_ticker = _FakeTicker(
        info={
            "symbol": "AAPL",
            "longName": "Apple Inc.",
            "quoteType": "EQUITY",
            "exchange": "NMS",
            "currency": "USD",
        }
    )
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: fake_ticker)

    result = yahoo_finance.fetch_asset_info("AAPL")

    assert result is not None
    assert result["source"] == "get_info"
    assert result["symbol"] == "AAPL"
    assert result["exchange"] == "NMS"
    assert result["currency"] == "USD"


def test_fetch_asset_info_falls_back_to_fast_info_when_rate_limited(monkeypatch):
    fake_ticker = _FakeTicker(
        info={"trailingPegRatio": None},
        fast_info={
            "quoteType": "EQUITY",
            "exchange": "NMS",
            "currency": "USD",
        },
    )
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: fake_ticker)

    result = yahoo_finance.fetch_asset_info("AAPL")

    assert result is not None
    assert result["source"] == "fast_info"
    assert result["quote_type"] == "EQUITY"
    assert result["exchange"] == "NMS"
    assert result["currency"] == "USD"


def test_fetch_asset_info_returns_none_when_all_endpoints_fail(monkeypatch):
    fake_ticker = _FakeTicker(
        info_exc=RuntimeError("429 Too Many Requests"),
        fast_info_exc=RuntimeError("429 Too Many Requests"),
    )
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: fake_ticker)

    assert yahoo_finance.fetch_asset_info("AAPL") is None


def test_sync_asset_succeeds_with_fast_info_fallback(monkeypatch):
    fake_ticker = _FakeTicker(
        info={},
        fast_info={"quoteType": "EQUITY", "exchange": "NMS", "currency": "USD"},
    )
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: fake_ticker)

    engine, db = _make_memory_db()
    try:
        result = sync_asset(db, "AAPL")
        assert result["action"] == "created"
        assert result["symbol"] == "AAPL"
        assert result["verification"] == "fast_info"
    finally:
        db.close()
        engine.dispose()


def test_sync_asset_succeeds_with_supported_assets_fallback(monkeypatch):
    fake_ticker = _FakeTicker(
        info_exc=RuntimeError("429 Too Many Requests"),
        fast_info=None,
    )
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: fake_ticker)

    engine, db = _make_memory_db()
    try:
        result = sync_asset(db, "AAPL")
        assert result["action"] == "created"
        assert result["symbol"] == "AAPL"
        assert result["verification"] == "supported_assets_fallback"
    finally:
        db.close()
        engine.dispose()


def test_sync_asset_rejects_mismatched_currency_from_fast_info(monkeypatch):
    fake_ticker = _FakeTicker(
        info={},
        fast_info={"quoteType": "EQUITY", "exchange": "NMS", "currency": "TWD"},
    )
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: fake_ticker)

    engine, db = _make_memory_db()
    try:
        with pytest.raises(ValueError, match="交易幣別不一致"):
            sync_asset(db, "AAPL")
    finally:
        db.close()
        engine.dispose()


def test_fetch_historical_data_skips_nan_ohlc_rows(monkeypatch):
    import pandas as pd

    df = pd.DataFrame(
        [
            {
                "Open": 100.0,
                "High": 101.0,
                "Low": 99.0,
                "Close": 100.5,
                "Adj Close": 100.5,
                "Volume": 1000,
                "Dividends": 0.0,
                "Stock Splits": 0.0,
            },
            {
                "Open": 90.4,
                "High": 92.05,
                "Low": 90.0,
                "Close": float("nan"),
                "Adj Close": float("nan"),
                "Volume": 124556,
                "Dividends": 0.0,
                "Stock Splits": 0.0,
            },
        ],
        index=pd.to_datetime(["2026-12-07", "2026-12-08"]),
    )

    class _FakeHistoryTicker:
        def history(self, **kwargs):
            return df

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", lambda symbol: _FakeHistoryTicker())

    result = yahoo_finance.fetch_historical_data("0050.TW", period="5d")
    assert result["price_count"] == 1
    assert len(result["prices"]) == 1
    assert result["prices"][0]["raw_data"]["close"] == 100.5

