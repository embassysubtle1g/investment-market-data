import pytest

from investment_market_data import SUPPORTED_FX_PAIRS, get_default_models


def test_supported_fx_pairs_are_valid_iso_codes():
    assert ("USD", "TWD") in SUPPORTED_FX_PAIRS
    for base, quote in SUPPORTED_FX_PAIRS:
        assert len(base) == 3 and base.isupper()
        assert len(quote) == 3 and quote.isupper()
        assert base != quote


def test_default_models_include_fx_tables():
    models = get_default_models()
    assert models.DataProvider.__tablename__ == "data_providers"
    assert models.ExchangeRate.__tablename__ == "exchange_rates"
