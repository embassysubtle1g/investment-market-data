from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class MarketDataBase(DeclarativeBase):
    pass


class Asset(MarketDataBase):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asset_type: Mapped[str] = mapped_column(String(20), nullable=False)
    security_type: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    isin: Mapped[str | None] = mapped_column(String(12), unique=True, nullable=True)
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    is_manual_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "asset_type IN ('equity', 'fund', 'index')",
            name="ck_assets_asset_type",
        ),
        CheckConstraint(
            "security_type IN ('common_stock', 'depositary_receipt', 'etf', 'index')",
            name="ck_assets_security_type",
        ),
    )


class AssetListing(MarketDataBase):
    __tablename__ = "asset_listings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asset_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    )
    exchange_mic: Mapped[str] = mapped_column(String(4), nullable=False)
    symbol: Mapped[str] = mapped_column(String(50), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    is_sync_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    is_manual_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from",
            name="ck_asset_listings_valid_dates",
        ),
        Index("ix_asset_listings_asset_id", "asset_id"),
        Index(
            "uq_asset_listings_active_exchange_symbol",
            "exchange_mic",
            "symbol",
            unique=True,
            postgresql_where=is_active.is_(True),
        ),
        Index(
            "uq_asset_listings_active_primary_per_asset",
            "asset_id",
            unique=True,
            postgresql_where=(is_active.is_(True) & is_primary.is_(True)),
        ),
    )


class AssetExternalID(MarketDataBase):
    __tablename__ = "asset_external_ids"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asset_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("assets.id", ondelete="RESTRICT"), nullable=True
    )
    listing_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("asset_listings.id", ondelete="RESTRICT"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    identifier_type: Mapped[str] = mapped_column(String(50), nullable=False)
    external_id: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "(asset_id IS NOT NULL AND listing_id IS NULL) "
            "OR (asset_id IS NULL AND listing_id IS NOT NULL)",
            name="ck_asset_external_ids_exactly_one_owner",
        ),
        Index("ix_asset_external_ids_asset_id", "asset_id"),
        Index("ix_asset_external_ids_listing_id", "listing_id"),
        Index(
            "uq_asset_external_ids_provider_type_external_id",
            "provider",
            "identifier_type",
            "external_id",
            unique=True,
            postgresql_where=is_active.is_(True),
        ),
        Index(
            "uq_asset_external_ids_active_asset_provider_type",
            "asset_id",
            "provider",
            "identifier_type",
            unique=True,
            postgresql_where=(is_active.is_(True) & asset_id.is_not(None)),
        ),
        Index(
            "uq_asset_external_ids_active_listing_provider_type",
            "listing_id",
            "provider",
            "identifier_type",
            unique=True,
            postgresql_where=(is_active.is_(True) & listing_id.is_not(None)),
        ),
    )


class CorporateAction(MarketDataBase):
    __tablename__ = "corporate_actions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("asset_listings.id", ondelete="RESTRICT"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(30), nullable=False)
    declaration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ex_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    cash_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    split_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_event_id: Mapped[str | None] = mapped_column(String(150), nullable=True)
    raw_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_corporate_actions_listing_effective_date", "listing_id", "effective_date"),
        Index("ix_corporate_actions_listing_ex_date", "listing_id", "ex_date"),
        Index(
            "uq_corporate_actions_provider_event",
            "provider",
            "provider_event_id",
            unique=True,
            postgresql_where=provider_event_id.is_not(None),
        ),
    )


class HistoricalPriceSource(MarketDataBase):
    __tablename__ = "historical_price_sources"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("asset_listings.id", ondelete="RESTRICT"), nullable=False
    )
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    source_symbol: Mapped[str | None] = mapped_column(String(50), nullable=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    adjusted_close: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    price_adjustment_basis: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unknown", server_default="unknown"
    )
    volume_adjustment_basis: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unknown", server_default="unknown"
    )
    raw_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "listing_id",
            "trade_date",
            "provider",
            name="uq_historical_price_sources_listing_date_provider",
        ),
        Index("ix_historical_price_sources_listing_date", "listing_id", "trade_date"),
    )


class HistoricalPrice(MarketDataBase):
    __tablename__ = "historical_prices"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("asset_listings.id", ondelete="RESTRICT"), nullable=False
    )
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    open: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    price_basis: Mapped[str] = mapped_column(
        String(30), nullable=False, default="as_traded", server_default="as_traded"
    )
    volume_basis: Mapped[str] = mapped_column(
        String(30), nullable=False, default="as_traded", server_default="as_traded"
    )
    price_adjustment_factor: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=1, server_default=text("1")
    )
    volume_adjustment_factor: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=1, server_default=text("1")
    )
    source_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("historical_price_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    normalization_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "listing_id",
            "trade_date",
            name="uq_historical_prices_listing_trade_date",
        ),
        Index("ix_historical_prices_trade_date", "trade_date"),
        Index(
            "ix_historical_prices_listing_basis_date",
            "listing_id",
            "price_basis",
            "trade_date",
        ),
    )


class DataProvider(MarketDataBase):
    __tablename__ = "data_providers"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    data_type: Mapped[str] = mapped_column(String(50), nullable=False)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (UniqueConstraint("code", name="uq_data_providers_code"),)


class ExchangeRate(MarketDataBase):
    __tablename__ = "exchange_rates"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(24, 12), nullable=False)
    rate_type: Mapped[str] = mapped_column(String(10), nullable=False)
    frequency: Mapped[str] = mapped_column(String(20), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    data_provider_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("data_providers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint("rate > 0", name="ck_exchange_rates_positive_rate"),
        CheckConstraint(
            "base_currency <> quote_currency",
            name="ck_exchange_rates_different_currencies",
        ),
        CheckConstraint(
            "rate_type IN ('mid', 'bid', 'ask')",
            name="ck_exchange_rates_rate_type",
        ),
        CheckConstraint(
            "frequency IN ('daily', 'hourly', 'minute', 'realtime')",
            name="ck_exchange_rates_frequency",
        ),
        UniqueConstraint(
            "data_provider_id",
            "base_currency",
            "quote_currency",
            "recorded_at",
            "rate_type",
            "frequency",
            name="uq_exchange_rates_provider_pair_time_type",
        ),
        Index(
            "ix_exchange_rates_currency_pair_time",
            "base_currency",
            "quote_currency",
            "frequency",
            "rate_type",
            "recorded_at",
        ),
    )


class SyncJob(MarketDataBase):
    __tablename__ = "sync_jobs"

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    symbols: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assets: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    fx: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

