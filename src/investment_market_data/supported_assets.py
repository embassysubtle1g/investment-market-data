"""
系統支援的金融商品設定。

本檔案是系統標準商品及 Listing 的授權設定。

規則：
1. Asset 由系統內部識別碼區分，不使用 ticker 作為主鍵。
2. 一個 Asset 可以有多個 Listings。
3. 一個 Listing 可以有多個外部資料來源識別碼。
4. 外部資料來源不得自行決定 Asset 的標準資料。
"""

SUPPORTED_ASSETS = {
    "apple_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "Apple Inc.",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNAS",
                "symbol": "AAPL",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "AAPL",
                    },
                ],
            },
        ],
    },
    "microsoft_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "Microsoft Corporation",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNAS",
                "symbol": "MSFT",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "MSFT",
                    },
                ],
            },
        ],
    },
    "alphabet_class_a_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "Alphabet Inc. Class A",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNAS",
                "symbol": "GOOGL",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "GOOGL",
                    },
                ],
            },
        ],
    },
    "alphabet_class_c_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "Alphabet Inc. Class C",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNAS",
                "symbol": "GOOG",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "GOOG",
                    },
                ],
            },
        ],
    },
    "amazon_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "Amazon.com, Inc.",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNAS",
                "symbol": "AMZN",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "AMZN",
                    },
                ],
            },
        ],
    },
    "nvidia_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "NVIDIA Corporation",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNAS",
                "symbol": "NVDA",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "NVDA",
                    },
                ],
            },
        ],
    },
    "tsmc_adr": {
        "asset": {
            "asset_type": "equity",
            "security_type": "depositary_receipt",
            "name": "Taiwan Semiconductor Manufacturing Company ADR",
            "country_code": None,
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XNYS",
                "symbol": "TSM",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "TSM",
                    },
                ],
            },
        ],
    },
    "tsmc_common_stock": {
        "asset": {
            "asset_type": "equity",
            "security_type": "common_stock",
            "name": "Taiwan Semiconductor Manufacturing Company Limited",
            "country_code": "TW",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XTAI",
                "symbol": "2330.TW",
                "currency": "TWD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "2330.TW",
                    },
                ],
            },
        ],
    },
    "yuanta_taiwan_top50_etf": {
        "asset": {
            "asset_type": "fund",
            "security_type": "etf",
            "name": "Yuanta Taiwan Top 50 ETF",
            "country_code": "TW",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "XTAI",
                "symbol": "0050.TW",
                "currency": "TWD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "0050.TW",
                    },
                ],
            },
        ],
    },
    "spdr_sp500_etf": {
        "asset": {
            "asset_type": "fund",
            "security_type": "etf",
            "name": "SPDR S&P 500 ETF Trust",
            "country_code": "US",
            "isin": None,
        },
        "listings": [
            {
                "exchange_mic": "ARCX",
                "symbol": "SPY",
                "currency": "USD",
                "is_primary": True,
                "identifiers": [
                    {
                        "provider": "yahoo_finance",
                        "identifier_type": "SYMBOL",
                        "external_id": "SPY",
                    },
                ],
            },
        ],
    },
}
