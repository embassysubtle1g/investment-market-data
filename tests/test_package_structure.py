from investment_market_data import (
    Asset,
    AssetExternalID,
    AssetListing,
    CorporateAction,
    HistoricalPrice,
    HistoricalPriceSource,
    SUPPORTED_ASSETS,
)
from investment_market_data.sync_service import get_supported_listing


def test_supported_assets_taxonomy_and_listings():
    """確認所有支援商品均符合統一分類標準且至少包含一個有效 Listing。"""

    allowed_asset_types = {"equity", "fund", "index"}
    allowed_security_types = {"common_stock", "depositary_receipt", "etf", "index"}

    for key, config in SUPPORTED_ASSETS.items():
        asset = config["asset"]
        assert asset["asset_type"] in allowed_asset_types, key
        assert asset["security_type"] in allowed_security_types, key
        assert len(config["listings"]) >= 1, key

        for listing in config["listings"]:
            assert len(listing["exchange_mic"]) == 4
            assert len(listing["currency"]) == 3
            assert len(listing["identifiers"]) >= 1


def test_get_supported_listing_lookup():
    asset_cfg, listing_cfg = get_supported_listing("2330.tw")
    assert asset_cfg["asset"]["name"] == "Taiwan Semiconductor Manufacturing Company Limited"
    assert listing_cfg["exchange_mic"] == "XTAI"
    assert listing_cfg["currency"] == "TWD"


def test_core_market_data_tables():
    assert Asset.__tablename__ == "assets"
    assert AssetListing.__tablename__ == "asset_listings"
    assert AssetExternalID.__tablename__ == "asset_external_ids"
    assert CorporateAction.__tablename__ == "corporate_actions"
    assert HistoricalPriceSource.__tablename__ == "historical_price_sources"
    assert HistoricalPrice.__tablename__ == "historical_prices"
