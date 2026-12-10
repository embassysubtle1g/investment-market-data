from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from investment_market_data import lookup_service
from investment_market_data.initialization_service import _get_sync_enabled_symbols
from investment_market_data.models import Asset, AssetExternalID, AssetListing, MarketDataBase
from investment_market_data.seed_service import register_asset_master, seed_supported_assets


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:")
    MarketDataBase.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, SessionLocal()


def test_seed_supported_assets_is_idempotent_and_populates_sync_list():
    engine, db = _make_memory_db()
    try:
        first = seed_supported_assets(db)
        assert first["created_assets"] > 0
        assert first["created_listings"] > 0

        second = seed_supported_assets(db)
        assert second["created_assets"] == 0
        assert second["created_listings"] == 0

        symbols = _get_sync_enabled_symbols(db)
        assert "AAPL" in symbols
        assert "2330.TW" in symbols
    finally:
        db.close()
        engine.dispose()


def test_register_asset_master_and_sync_enabled_filter():
    engine, db = _make_memory_db()
    try:
        res = register_asset_master(
            db,
            asset_data={
                "asset_type": "equity",
                "security_type": "common_stock",
                "name": "Palantir Technologies Inc.",
                "country_code": "US",
                "isin": "US69608A1088",
            },
            listing_data={
                "exchange_mic": "XNAS",
                "symbol": "PLTR",
                "currency": "USD",
                "is_primary": True,
                "is_sync_enabled": False,
            },
            identifiers=[
                {
                    "owner": "asset",
                    "provider": "sec_edgar",
                    "identifier_type": "CIK",
                    "external_id": "0001321655",
                },
                {
                    "owner": "listing",
                    "provider": "openfigi",
                    "identifier_type": "FIGI",
                    "external_id": "BBG000N7B2L7",
                },
            ],
        )

        assert res["symbol"] == "PLTR"
        assert res["asset_action"] == "created"
        assert res["created_identifiers"] == 3  # CIK + FIGI + yahoo_finance:SYMBOL

        asset = db.get(Asset, res["asset_id"])
        listing = db.get(AssetListing, res["listing_id"])
        assert asset is not None
        assert listing is not None
        assert listing.is_sync_enabled is False

        # is_sync_enabled=False 的標的不會出現在排程同步清單中
        sync_symbols = _get_sync_enabled_symbols(db)
        assert "PLTR" not in sync_symbols

        ext_rows = db.scalars(select(AssetExternalID)).all()
        assert len(ext_rows) == 3
    finally:
        db.close()
        engine.dispose()


def test_lookup_asset_combines_authoritative_sources(monkeypatch):
    monkeypatch.setattr(
        lookup_service,
        "fetch_asset_info",
        lambda sym: {
            "source": "get_info",
            "symbol": sym,
            "name": "Palantir Technologies Inc.",
            "quote_type": "EQUITY",
            "exchange": "NMS",
            "currency": "USD",
            "country": "United States",
            "isin": "US69608A1088",
        },
    )
    monkeypatch.setattr(
        lookup_service,
        "lookup_sec_edgar",
        lambda sym: {
            "matched": True,
            "cik": "0001321655",
            "name": "Palantir Technologies Inc.",
            "ticker": "PLTR",
            "exchange": "Nasdaq",
            "exchange_mic": "XNAS",
        },
    )
    monkeypatch.setattr(
        lookup_service,
        "lookup_twse_tpex",
        lambda sym: {"matched": False, "skipped": True},
    )
    monkeypatch.setattr(
        lookup_service,
        "lookup_openfigi",
        lambda sym, mic_code=None, isin=None: {
            "matched": True,
            "figi": "BBG000N7B2L7",
            "share_class_figi": "BBG001T4J802",
            "asset_type": "equity",
            "security_type": "common_stock",
        },
    )

    result = lookup_service.lookup_asset("pltr")
    assert result["symbol"] == "PLTR"
    assert result["warnings"] == []
    assert result["suggested"]["asset"]["country_code"] == "US"
    assert result["suggested"]["listing"]["exchange_mic"] == "XNAS"
    ids = {(i["provider"], i["identifier_type"], i["external_id"]) for i in result["suggested"]["identifiers"]}
    assert ("sec_edgar", "CIK", "0001321655") in ids
    assert ("openfigi", "FIGI", "BBG000N7B2L7") in ids
    assert ("yahoo_finance", "SYMBOL", "PLTR") in ids
