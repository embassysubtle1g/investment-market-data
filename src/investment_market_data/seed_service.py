from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.models import Asset, AssetExternalID, AssetListing
from investment_market_data.supported_assets import SUPPORTED_ASSETS

VALID_ASSET_TYPES = {"equity", "fund", "index"}
VALID_SECURITY_TYPES = {"common_stock", "depositary_receipt", "etf", "index"}


def _upsert_external_id(
    db: Session,
    *,
    owner: str,
    owner_id: int,
    provider: str,
    identifier_type: str,
    external_id: str,
) -> bool:
    existing = db.scalar(
        select(AssetExternalID).where(
            AssetExternalID.provider == provider,
            AssetExternalID.identifier_type == identifier_type,
            AssetExternalID.external_id == external_id,
            AssetExternalID.is_active.is_(True),
        )
    )
    if existing is not None:
        if owner == "asset" and existing.asset_id != owner_id:
            raise ValueError(
                f"外部識別碼衝突：{provider}/{identifier_type}={external_id} 已綁定其他 Asset ({existing.asset_id})"
            )
        if owner == "listing" and existing.listing_id != owner_id:
            raise ValueError(
                f"外部識別碼衝突：{provider}/{identifier_type}={external_id} 已綁定其他 Listing ({existing.listing_id})"
            )
        return False

    kwargs: dict[str, Any] = {
        "provider": provider,
        "identifier_type": identifier_type,
        "external_id": external_id,
        "is_active": True,
    }
    if owner == "asset":
        kwargs["asset_id"] = owner_id
    elif owner == "listing":
        kwargs["listing_id"] = owner_id
    else:
        raise ValueError(f"不支援的識別碼擁有者層級：{owner}")

    db.add(AssetExternalID(**kwargs))
    db.flush()
    return True


def seed_supported_assets(db: Session) -> dict[str, Any]:
    """
    將 SUPPORTED_ASSETS 作為初始 Seed 匯入資料庫（冪等，不覆寫既有資料）。
    """

    created_assets = 0
    created_listings = 0
    created_identifiers = 0
    skipped_listings = 0

    for cfg in SUPPORTED_ASSETS.values():
        asset_data = cfg["asset"]
        asset: Asset | None = None

        if asset_data.get("isin"):
            asset = db.scalar(
                select(Asset).where(
                    Asset.isin == asset_data["isin"],
                    Asset.is_active.is_(True),
                )
            )

        if asset is None:
            for l_cfg in cfg["listings"]:
                existing_listing = db.scalar(
                    select(AssetListing).where(
                        AssetListing.exchange_mic == l_cfg["exchange_mic"],
                        AssetListing.symbol == l_cfg["symbol"],
                        AssetListing.is_active.is_(True),
                    )
                )
                if existing_listing is not None:
                    asset = db.get(Asset, existing_listing.asset_id)
                    break

        if asset is None:
            asset = Asset(
                asset_type=asset_data["asset_type"],
                security_type=asset_data["security_type"],
                name=asset_data["name"],
                country_code=asset_data.get("country_code"),
                isin=asset_data.get("isin"),
                is_active=True,
                is_manual_override=False,
            )
            db.add(asset)
            db.flush()
            created_assets += 1

        for l_cfg in cfg["listings"]:
            listing = db.scalar(
                select(AssetListing).where(
                    AssetListing.exchange_mic == l_cfg["exchange_mic"],
                    AssetListing.symbol == l_cfg["symbol"],
                    AssetListing.is_active.is_(True),
                )
            )
            if listing is None:
                listing = AssetListing(
                    asset_id=asset.id,
                    exchange_mic=l_cfg["exchange_mic"],
                    symbol=l_cfg["symbol"],
                    currency=l_cfg["currency"],
                    is_primary=bool(l_cfg.get("is_primary", False)),
                    is_active=True,
                    is_sync_enabled=True,
                    is_manual_override=False,
                )
                db.add(listing)
                db.flush()
                created_listings += 1
            else:
                skipped_listings += 1

            for ident in l_cfg.get("identifiers", []):
                if _upsert_external_id(
                    db,
                    owner="listing",
                    owner_id=listing.id,
                    provider=ident["provider"],
                    identifier_type=ident["identifier_type"],
                    external_id=ident["external_id"],
                ):
                    created_identifiers += 1

    db.commit()
    return {
        "created_assets": created_assets,
        "created_listings": created_listings,
        "created_identifiers": created_identifiers,
        "skipped_listings": skipped_listings,
    }


def register_asset_master(
    db: Session,
    *,
    asset_data: dict[str, Any],
    listing_data: dict[str, Any],
    identifiers: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """
    由管理員確認後註冊新商品主檔（Asset + AssetListing + AssetExternalID）。
    """

    asset_type = str(asset_data["asset_type"]).strip()
    security_type = str(asset_data["security_type"]).strip()
    if asset_type not in VALID_ASSET_TYPES:
        raise ValueError(f"不支援的 asset_type：{asset_type}")
    if security_type not in VALID_SECURITY_TYPES:
        raise ValueError(f"不支援的 security_type：{security_type}")

    exchange_mic = str(listing_data["exchange_mic"]).strip().upper()
    symbol = str(listing_data["symbol"]).strip().upper()
    currency = str(listing_data["currency"]).strip().upper()
    if len(exchange_mic) != 4:
        raise ValueError(f"exchange_mic 必須為 4 碼 ISO 10383 代碼：{exchange_mic}")
    if len(currency) != 3:
        raise ValueError(f"currency 必須為 3 碼 ISO 4217 代碼：{currency}")

    isin = asset_data.get("isin")
    if isin:
        isin = str(isin).strip().upper()
    country_code = asset_data.get("country_code")
    if country_code:
        country_code = str(country_code).strip().upper()
        if len(country_code) != 2:
            raise ValueError(f"country_code 必須為 2 碼國碼：{country_code}")

    existing_listing = db.scalar(
        select(AssetListing).where(
            AssetListing.exchange_mic == exchange_mic,
            AssetListing.symbol == symbol,
            AssetListing.is_active.is_(True),
        )
    )
    if existing_listing is not None:
        raise ValueError(f"商品掛牌已存在：{exchange_mic}:{symbol} (listing_id={existing_listing.id})")

    asset: Asset | None = None
    if isin:
        asset = db.scalar(
            select(Asset).where(Asset.isin == isin, Asset.is_active.is_(True))
        )

    asset_action = "reused"
    if asset is None:
        asset = Asset(
            asset_type=asset_type,
            security_type=security_type,
            name=str(asset_data["name"]).strip(),
            isin=isin,
            country_code=country_code,
            is_active=True,
            is_manual_override=bool(asset_data.get("is_manual_override", False)),
        )
        db.add(asset)
        db.flush()
        asset_action = "created"

    is_primary = bool(listing_data.get("is_primary", True))
    if is_primary:
        existing_primary = db.scalar(
            select(AssetListing).where(
                AssetListing.asset_id == asset.id,
                AssetListing.is_primary.is_(True),
                AssetListing.is_active.is_(True),
            )
        )
        if existing_primary is not None:
            is_primary = False

    listing = AssetListing(
        asset_id=asset.id,
        exchange_mic=exchange_mic,
        symbol=symbol,
        currency=currency,
        is_primary=is_primary,
        is_active=True,
        is_sync_enabled=bool(listing_data.get("is_sync_enabled", True)),
        is_manual_override=bool(listing_data.get("is_manual_override", False)),
    )
    db.add(listing)
    db.flush()

    created_identifiers = 0
    for ident in identifiers or []:
        owner = str(ident.get("owner", "listing")).strip().lower()
        owner_id = asset.id if owner == "asset" else listing.id
        if _upsert_external_id(
            db,
            owner=owner,
            owner_id=owner_id,
            provider=str(ident["provider"]).strip(),
            identifier_type=str(ident["identifier_type"]).strip(),
            external_id=str(ident["external_id"]).strip(),
        ):
            created_identifiers += 1

    # 確保至少有 yahoo_finance:SYMBOL 供後續歷史價格同步使用
    if _upsert_external_id(
        db,
        owner="listing",
        owner_id=listing.id,
        provider="yahoo_finance",
        identifier_type="SYMBOL",
        external_id=symbol,
    ):
        created_identifiers += 1

    db.commit()
    return {
        "asset_id": asset.id,
        "listing_id": listing.id,
        "symbol": listing.symbol,
        "exchange_mic": listing.exchange_mic,
        "currency": listing.currency,
        "asset_action": asset_action,
        "created_identifiers": created_identifiers,
    }
