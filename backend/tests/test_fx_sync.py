from investment_market_data.fx_sync_service import SUPPORTED_FX_PAIRS
from investment_market_data.models import DataProvider, ExchangeRate


def test_supported_fx_pairs_are_valid_iso_codes():
    assert ("USD", "TWD") in SUPPORTED_FX_PAIRS
    for base, quote in SUPPORTED_FX_PAIRS:
        assert len(base) == 3 and base.isupper()
        assert len(quote) == 3 and quote.isupper()
        assert base != quote


def test_fx_models_table_names():
    assert DataProvider.__tablename__ == "data_providers"
    assert ExchangeRate.__tablename__ == "exchange_rates"
