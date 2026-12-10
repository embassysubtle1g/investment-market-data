from typing import Any

from investment_market_data.providers.openfigi import lookup_openfigi
from investment_market_data.providers.sec_edgar import lookup_sec_edgar
from investment_market_data.providers.twse import lookup_twse_tpex
from investment_market_data.providers.yahoo_finance import fetch_asset_info

YAHOO_EXCHANGE_TO_MIC = {
    "NMS": "XNAS",
    "NGM": "XNAS",
    "NCM": "XNAS",
    "NYQ": "XNYS",
    "ASE": "XASE",
    "PCX": "ARCX",
    "BTS": "BATS",
    "TAI": "XTAI",
    "TWO": "ROCO",
    "HKG": "XHKG",
    "TYO": "XTKS",
    "LSE": "XLON",
}

YAHOO_QUOTE_TYPE_MAP = {
    "EQUITY": ("equity", "common_stock"),
    "ETF": ("fund", "etf"),
    "MUTUALFUND": ("fund", "etf"),
    "INDEX": ("index", "index"),
}

COUNTRY_NAME_TO_ISO2 = {
    "UNITED STATES": "US",
    "TAIWAN": "TW",
    "HONG KONG": "HK",
    "JAPAN": "JP",
    "UNITED KINGDOM": "GB",
    "GERMANY": "DE",
    "CANADA": "CA",
    "SINGAPORE": "SG",
}


def _infer_country_code(
    symbol: str,
    yahoo_country: str | None,
    sec_hit: dict[str, Any],
    twse_hit: dict[str, Any],
    security_type: str | None,
) -> str | None:
    if twse_hit.get("matched"):
        return "TW"
    if symbol.endswith((".TW", ".TWO")):
        return "TW"
    if symbol.endswith(".HK"):
        return "HK"
    if symbol.endswith(".T"):
        return "JP"
    if symbol.endswith(".L"):
        return "GB"
    if security_type == "depositary_receipt":
        # ADR/GDR 發行公司常在海外，若無明確標註則留空或由管理員確認
        if yahoo_country:
            return COUNTRY_NAME_TO_ISO2.get(yahoo_country.strip().upper())
        return None
    if yahoo_country:
        mapped = COUNTRY_NAME_TO_ISO2.get(yahoo_country.strip().upper())
        if mapped:
            return mapped
        if len(yahoo_country.strip()) == 2:
            return yahoo_country.strip().upper()
    if sec_hit.get("matched"):
        return "US"
    return None


def lookup_asset(symbol: str) -> dict[str, Any]:
    """
    從多個權威與行情來源（SEC EDGAR、TWSE/TPEx、OpenFIGI、Yahoo Finance）
    交叉查詢商品資訊並產生標準化建議，不寫入資料庫。
    """

    normalized = symbol.strip().upper()
    if not normalized:
        raise ValueError("商品代號不可為空")

    warnings: list[str] = []

    try:
        yahoo_info = fetch_asset_info(normalized)
    except Exception as exc:
        yahoo_info = None
        warnings.append(f"Yahoo Finance 查詢失敗：{exc}")

    sec_info = lookup_sec_edgar(normalized)
    if sec_info.get("error"):
        warnings.append(f"SEC EDGAR 查詢受限或失敗（可設定 SEC_USER_AGENT 環境變數為真實聯絡 Email）：{sec_info['error']}")
    twse_info = lookup_twse_tpex(normalized)

    yahoo_mic = (
        YAHOO_EXCHANGE_TO_MIC.get((yahoo_info or {}).get("exchange") or "")
        if yahoo_info
        else None
    )
    mic_hint = twse_info.get("exchange_mic") or sec_info.get("exchange_mic") or yahoo_mic
    isin_hint = (yahoo_info or {}).get("isin")

    figi_info = lookup_openfigi(
        normalized,
        mic_code=mic_hint,
        isin=isin_hint,
    )

    # 1. 決定交易所 MIC
    exchange_mic = twse_info.get("exchange_mic") or yahoo_mic or sec_info.get("exchange_mic")
    if sec_info.get("exchange_mic") and yahoo_mic and sec_info["exchange_mic"] != yahoo_mic:
        warnings.append(
            f"交易所 MIC 不一致：SEC EDGAR 為 {sec_info['exchange_mic']}，"
            f"Yahoo Finance 為 {yahoo_mic}，請人工確認"
        )
    if not exchange_mic:
        warnings.append("無法自動推斷 ISO 10383 交易所 MIC，註冊前請手動填入（例如 XNAS / XNYS / XTAI）")

    # 2. 決定資產類型
    asset_type = figi_info.get("asset_type")
    security_type = figi_info.get("security_type")
    if not asset_type or not security_type:
        yq = ((yahoo_info or {}).get("quote_type") or "").strip().upper()
        y_asset, y_sec = YAHOO_QUOTE_TYPE_MAP.get(yq, (None, None))
        asset_type = asset_type or y_asset or "equity"
        security_type = security_type or y_sec or "common_stock"
        if not figi_info.get("matched"):
            warnings.append("OpenFIGI 未匹配到分類，已暫依 Yahoo Finance / 預設值推斷")

    # 3. 決定名稱與幣別
    name = (
        (yahoo_info or {}).get("name")
        or sec_info.get("name")
        or twse_info.get("name")
        or figi_info.get("name")
        or normalized
    )
    currency = (
        (yahoo_info or {}).get("currency")
        or twse_info.get("currency")
        or ("USD" if sec_info.get("matched") else None)
    )
    if currency:
        currency = str(currency).strip().upper()
    else:
        warnings.append("無法自動推斷交易幣別，註冊前請手動填入（例如 USD / TWD）")

    country_code = _infer_country_code(
        normalized,
        (yahoo_info or {}).get("country"),
        sec_info,
        twse_info,
        security_type,
    )

    if yahoo_info is None:
        warnings.append("Yahoo Finance 未查到報價資訊，請確認代號是否正確或可否取得歷史股價")
    elif yahoo_info.get("source") == "fast_info":
        warnings.append("Yahoo Finance 僅取得 fast_info（缺少完整名稱與國別），建議核對名稱")

    # 4. 彙整建議的外部識別碼（owner: asset 或 listing）
    identifiers: list[dict[str, str]] = []
    if sec_info.get("matched") and sec_info.get("cik"):
        identifiers.append(
            {
                "owner": "asset",
                "provider": "sec_edgar",
                "identifier_type": "CIK",
                "external_id": sec_info["cik"],
            }
        )
    if figi_info.get("matched"):
        if figi_info.get("share_class_figi"):
            identifiers.append(
                {
                    "owner": "asset",
                    "provider": "openfigi",
                    "identifier_type": "SHARE_CLASS_FIGI",
                    "external_id": figi_info["share_class_figi"],
                }
            )
        if figi_info.get("figi"):
            identifiers.append(
                {
                    "owner": "listing",
                    "provider": "openfigi",
                    "identifier_type": "FIGI",
                    "external_id": figi_info["figi"],
                }
            )
    if yahoo_info is not None:
        identifiers.append(
            {
                "owner": "listing",
                "provider": "yahoo_finance",
                "identifier_type": "SYMBOL",
                "external_id": normalized,
            }
        )

    return {
        "symbol": normalized,
        "warnings": warnings,
        "suggested": {
            "asset": {
                "asset_type": asset_type,
                "security_type": security_type,
                "name": name,
                "country_code": country_code,
                "isin": isin_hint,
            },
            "listing": {
                "exchange_mic": exchange_mic,
                "symbol": normalized,
                "currency": currency,
                "is_primary": True,
                "is_sync_enabled": True,
            },
            "identifiers": identifiers,
        },
        "sources": {
            "sec_edgar": sec_info,
            "twse_tpex": twse_info,
            "openfigi": figi_info,
            "yahoo_finance": yahoo_info if yahoo_info is not None else {"matched": False},
        },
    }
