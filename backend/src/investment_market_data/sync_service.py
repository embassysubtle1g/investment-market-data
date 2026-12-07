from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.models import MarketDataModels, get_default_models
from investment_market_data.providers.yahoo_finance import fetch_asset_info
from investment_market_data.supported_assets import SUPPORTED_ASSETS


# Yahoo Finance 交易所代碼轉換成 ISO 10383 MIC。
EXCHANGE_MIC_MAP = {
    "NMS": "XNAS",
    "NYQ": "XNYS",
    "TAI": "XTAI",
    "PCX": "ARCX",
}

# Yahoo Finance 商品類型對應系統的大分類。
QUOTE_TYPE_MAP = {
    "equity": "EQUITY",
    "fund": "ETF",
    "index": "INDEX",
}


def get_supported_listing(symbol: str) -> tuple[dict, dict]:
    """從系統支援清單取得 Asset 與 Listing 設定。"""

    normalized_symbol = symbol.strip().upper()

    for asset_config in SUPPORTED_ASSETS.values():
        for listing_config in asset_config["listings"]:
            if listing_config["symbol"].upper() == normalized_symbol:
                return asset_config, listing_config

    raise ValueError(f"系統尚未支援此交易代號：{normalized_symbol}")


def _validate_asset_identity(asset: Any, asset_data: dict) -> None:
    """驗證既有 Asset 與目標商品身分是否一致，禁止跨類型或跨 ISIN 自動合併。"""

    if asset.asset_type != asset_data["asset_type"]:
        raise ValueError(
            f"商品大類衝突：既有 {asset.asset_type}，預期 {asset_data['asset_type']}"
        )

    if asset.security_type != asset_data["security_type"]:
        raise ValueError(
            f"證券類型衝突：既有 {asset.security_type}，預期 {asset_data['security_type']}"
        )

    target_isin = asset_data.get("isin")
    if target_isin and asset.isin and asset.isin != target_isin:
        raise ValueError(f"ISIN 衝突：既有 {asset.isin}，預期 {target_isin}")


def _find_asset_by_identifiers(
    db: Session,
    asset_config: dict,
    models: MarketDataModels,
) -> Any | None:
    """依標準 ISIN 與 Asset 層級外部識別碼尋找既有 Asset，若對應多個 Asset 則拋出衝突錯誤。"""

    Asset = models.Asset
    AssetExternalID = models.AssetExternalID

    asset_data = asset_config["asset"]
    matched_assets: dict[int, Any] = {}

    target_isin = asset_data.get("isin")
    if target_isin:
        by_isin = db.scalar(
            select(Asset).where(
                Asset.isin == target_isin,
                Asset.is_active.is_(True),
            )
        )
        if by_isin is not None:
            matched_assets[by_isin.id] = by_isin

    for identifier in asset_config.get("identifiers", []):
        ext = db.scalar(
            select(AssetExternalID).where(
                AssetExternalID.provider == identifier["provider"],
                AssetExternalID.identifier_type == identifier["identifier_type"],
                AssetExternalID.external_id == identifier["external_id"],
                AssetExternalID.is_active.is_(True),
            )
        )
        if ext is not None:
            if ext.asset_id is None:
                raise ValueError(
                    f"外部識別碼層級衝突，應為 Asset 層級："
                    f"{identifier['provider']}/{identifier['identifier_type']}/{identifier['external_id']}"
                )
            matched_asset = db.get(Asset, ext.asset_id)
            if matched_asset is None or not matched_asset.is_active:
                raise ValueError("外部識別碼所屬的 Asset 不存在或已停用")
            matched_assets[matched_asset.id] = matched_asset

    if len(matched_assets) > 1:
        raise ValueError("ISIN 與外部識別碼分別指向不同 Asset，需人工確認")

    if matched_assets:
        asset = next(iter(matched_assets.values()))
        _validate_asset_identity(asset, asset_data)
        return asset

    return None


def sync_asset(
    db: Session,
    symbol: str,
    models: MarketDataModels | None = None,
) -> dict:
    """
    依照跨來源識別優先順序建立或更新 Asset、Listing 與 External ID：
    1. Listing 層級 AssetExternalID (provider + identifier_type + external_id)
    2. Asset 標準 ISIN 與 Asset 層級 AssetExternalID
    3. AssetListing (exchange_mic + symbol)
    4. 授權設定檔中的同 Asset 其他掛牌 (sibling listings)

    任何身分、交易所或 ISIN 衝突一律停止並拋出錯誤，禁止自動合併。
    """

    models = models or get_default_models()
    Asset = models.Asset
    AssetListing = models.AssetListing
    AssetExternalID = models.AssetExternalID

    asset_config, listing_config = get_supported_listing(symbol)
    asset_data = asset_config["asset"]

    normalized_symbol = listing_config["symbol"]
    exchange_mic = listing_config["exchange_mic"]
    currency = listing_config["currency"]

    info = fetch_asset_info(normalized_symbol)

    expected_quote_type = QUOTE_TYPE_MAP.get(asset_data["asset_type"])
    if expected_quote_type is None:
        raise ValueError(f"尚未設定商品類型驗證規則：{asset_data['asset_type']}")

    if info is not None:
        verification = info.get("source") or "get_info"

        returned_symbol = info.get("symbol")
        if (
            returned_symbol
            and returned_symbol.strip().upper() != normalized_symbol.upper()
        ):
            raise ValueError(
                f"交易代號不一致：預期 {normalized_symbol}，實際 {returned_symbol}"
            )

        returned_quote_type = info.get("quote_type")
        if (
            returned_quote_type is not None
            and returned_quote_type != expected_quote_type
        ):
            raise ValueError(
                f"商品類型不一致：預期 {expected_quote_type}，實際 {returned_quote_type}"
            )

        returned_exchange = info.get("exchange")
        if returned_exchange is not None:
            actual_mic = EXCHANGE_MIC_MAP.get(returned_exchange)
            if actual_mic != exchange_mic:
                raise ValueError(
                    f"交易所不一致：預期 {exchange_mic}，實際 {actual_mic or returned_exchange}"
                )

        returned_currency = info.get("currency")
        if returned_currency is not None and returned_currency != currency:
            raise ValueError(
                f"交易幣別不一致：預期 {currency}，實際 {returned_currency}"
            )
    else:
        verification = "supported_assets_fallback"

    try:
        created = False
        listing = None
        asset = None

        # 步驟 1：先依 Listing 層級外部識別碼查找既有 Listing
        matched_listings: dict[int, Any] = {}
        for identifier in listing_config["identifiers"]:
            ext = db.scalar(
                select(AssetExternalID).where(
                    AssetExternalID.provider == identifier["provider"],
                    AssetExternalID.identifier_type == identifier["identifier_type"],
                    AssetExternalID.external_id == identifier["external_id"],
                    AssetExternalID.is_active.is_(True),
                )
            )
            if ext is not None:
                if ext.listing_id is None:
                    raise ValueError(
                        f"外部識別碼層級衝突，應為 Listing 層級："
                        f"{identifier['provider']}/{identifier['identifier_type']}/{identifier['external_id']}"
                    )
                ext_listing = db.get(AssetListing, ext.listing_id)
                if ext_listing is None or not ext_listing.is_active:
                    raise ValueError("外部識別碼所屬的 Listing 不存在或已停用")
                matched_listings[ext_listing.id] = ext_listing

        if len(matched_listings) > 1:
            raise ValueError("Listing 外部識別碼指向多個不同 Listing，需人工確認")

        if matched_listings:
            listing = next(iter(matched_listings.values()))
            if listing.exchange_mic != exchange_mic or listing.symbol != normalized_symbol:
                raise ValueError(
                    f"外部識別碼與既有 Listing 市場代號衝突："
                    f"既有 {listing.exchange_mic}/{listing.symbol}，"
                    f"預期 {exchange_mic}/{normalized_symbol}"
                )
            asset = db.get(Asset, listing.asset_id)
            if asset is None or not asset.is_active:
                raise ValueError("Listing 所屬的 Asset 不存在或已停用")
            _validate_asset_identity(asset, asset_data)

        # 步驟 2：依 ISIN 與 Asset 層級外部識別碼查找既有 Asset
        asset_by_id = _find_asset_by_identifiers(db, asset_config, models)
        if asset is not None and asset_by_id is not None and asset.id != asset_by_id.id:
            raise ValueError("Listing 所屬 Asset 與 ISIN/外部識別碼匹配的 Asset 不一致，需人工確認")
        if asset is None:
            asset = asset_by_id

        # 步驟 3：若尚未找到 Listing，改依 MIC + Symbol 查找
        if listing is None:
            by_mic_symbol = db.scalar(
                select(AssetListing).where(
                    AssetListing.exchange_mic == exchange_mic,
                    AssetListing.symbol == normalized_symbol,
                    AssetListing.is_active.is_(True),
                )
            )
            if by_mic_symbol is not None:
                listing_asset = db.get(Asset, by_mic_symbol.asset_id)
                if listing_asset is None or not listing_asset.is_active:
                    raise ValueError("Listing 所屬的 Asset 不存在或已停用")
                _validate_asset_identity(listing_asset, asset_data)
                if asset is not None and listing_asset.id != asset.id:
                    raise ValueError("MIC + Symbol 對應的 Asset 與 ISIN 匹配的 Asset 不一致，需人工確認")
                listing = by_mic_symbol
                asset = listing_asset

        # 步驟 4：若仍無 Asset，檢查同系統設定檔中的其他市場掛牌
        if asset is None:
            existing_assets: dict[int, Any] = {}
            for sibling in asset_config["listings"]:
                sibling_listing = db.scalar(
                    select(AssetListing).where(
                        AssetListing.exchange_mic == sibling["exchange_mic"],
                        AssetListing.symbol == sibling["symbol"],
                        AssetListing.is_active.is_(True),
                    )
                )
                if sibling_listing is not None:
                    sibling_asset = db.get(Asset, sibling_listing.asset_id)
                    if sibling_asset is None or not sibling_asset.is_active:
                        raise ValueError("既有 Listing 所屬的 Asset 不存在或已停用")
                    _validate_asset_identity(sibling_asset, asset_data)
                    existing_assets[sibling_asset.id] = sibling_asset

            if len(existing_assets) > 1:
                raise ValueError(
                    "同一系統商品的既有 Listing 分別指向不同 Asset，需人工確認"
                )
            if existing_assets:
                asset = next(iter(existing_assets.values()))

        # 步驟 5：建立缺少的 Asset / Listing
        if asset is None:
            asset = Asset(**asset_data)
            db.add(asset)
            db.flush()

        if listing is None:
            listing = AssetListing(
                asset_id=asset.id,
                exchange_mic=exchange_mic,
                symbol=normalized_symbol,
                currency=currency,
                is_primary=listing_config["is_primary"],
            )
            db.add(listing)
            db.flush()
            created = True

        for field, value in asset_data.items():
            if field == "isin" and value is None and asset.isin is not None:
                continue
            setattr(asset, field, value)

        listing.currency = currency
        listing.is_primary = listing_config["is_primary"]

        external_id_ids = []

        for identifier in asset_config.get("identifiers", []):
            provider = identifier["provider"]
            identifier_type = identifier["identifier_type"]
            external_id_value = identifier["external_id"]

            external_id = db.scalar(
                select(AssetExternalID).where(
                    AssetExternalID.provider == provider,
                    AssetExternalID.identifier_type == identifier_type,
                    AssetExternalID.external_id == external_id_value,
                    AssetExternalID.is_active.is_(True),
                )
            )

            if external_id is not None:
                if external_id.asset_id != asset.id:
                    raise ValueError(
                        f"外部識別碼已被其他 Asset 或 Listing 使用："
                        f"{provider}/{identifier_type}/{external_id_value}"
                    )
            else:
                external_id = AssetExternalID(
                    asset_id=asset.id,
                    provider=provider,
                    identifier_type=identifier_type,
                    external_id=external_id_value,
                )
                db.add(external_id)
                db.flush()

            external_id_ids.append(external_id.id)

        for identifier in listing_config["identifiers"]:
            provider = identifier["provider"]
            identifier_type = identifier["identifier_type"]
            external_id_value = identifier["external_id"]

            external_id = db.scalar(
                select(AssetExternalID).where(
                    AssetExternalID.provider == provider,
                    AssetExternalID.identifier_type == identifier_type,
                    AssetExternalID.external_id == external_id_value,
                    AssetExternalID.is_active.is_(True),
                )
            )

            if external_id is not None:
                if external_id.listing_id != listing.id:
                    raise ValueError(
                        f"外部識別碼已被其他 Listing 使用："
                        f"{provider}/{identifier_type}/{external_id_value}"
                    )
            else:
                external_id = AssetExternalID(
                    listing_id=listing.id,
                    provider=provider,
                    identifier_type=identifier_type,
                    external_id=external_id_value,
                )
                db.add(external_id)
                db.flush()

            external_id_ids.append(external_id.id)

        db.commit()

        return {
            "action": "created" if created else "updated",
            "asset_id": asset.id,
            "listing_id": listing.id,
            "external_id_ids": external_id_ids,
            "symbol": normalized_symbol,
            "name": asset.name,
            "verification": verification,
        }

    except Exception:
        db.rollback()
        raise
