import os
from typing import Any

import httpx

OPENFIGI_MAPPING_URL = "https://api.openfigi.com/v3/mapping"

OPENFIGI_SECURITY_TYPE_MAP = {
    "COMMON STOCK": ("equity", "common_stock"),
    "ADR": ("equity", "depositary_receipt"),
    "GDR": ("equity", "depositary_receipt"),
    "DEPOSITARY RECEIPT": ("equity", "depositary_receipt"),
    "ETP": ("fund", "etf"),
    "ETF": ("fund", "etf"),
    "INDEX": ("index", "index"),
}


def _strip_exchange_suffix(symbol: str) -> str:
    upper = symbol.strip().upper()
    for suffix in (".TW", ".TWO", ".HK", ".T", ".L"):
        if upper.endswith(suffix):
            return upper[: -len(suffix)]
    return upper


def _map_security_type(raw_type2: str | None, raw_type: str | None) -> tuple[str | None, str | None]:
    for candidate in (raw_type2, raw_type):
        if not candidate:
            continue
        key = candidate.strip().upper()
        if key in OPENFIGI_SECURITY_TYPE_MAP:
            return OPENFIGI_SECURITY_TYPE_MAP[key]
        if "ETF" in key or "ETP" in key:
            return ("fund", "etf")
        if "ADR" in key or "DEPOSITARY" in key:
            return ("equity", "depositary_receipt")
        if "COMMON" in key:
            return ("equity", "common_stock")
    return (None, None)


def lookup_openfigi(
    symbol: str,
    *,
    mic_code: str | None = None,
    isin: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """透過 OpenFIGI API 查詢 FIGI、Share Class FIGI 與標準證券分類。"""

    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("OPENFIGI_API_KEY")
    if api_key:
        headers["X-OPENFIGI-APIKEY"] = api_key

    job: dict[str, Any]
    if isin:
        job = {"idType": "ID_ISIN", "idValue": isin.strip().upper()}
    else:
        job = {"idType": "TICKER", "idValue": _strip_exchange_suffix(symbol)}
    if mic_code:
        job["micCode"] = mic_code.strip().upper()

    try:
        with httpx.Client(timeout=timeout, headers=headers) as client:
            resp = client.post(OPENFIGI_MAPPING_URL, json=[job])
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        return {"matched": False, "error": str(exc)}

    if not isinstance(payload, list) or not payload:
        return {"matched": False}

    first_result = payload[0]
    data = first_result.get("data") if isinstance(first_result, dict) else None
    if not data:
        return {
            "matched": False,
            "warning": first_result.get("error") if isinstance(first_result, dict) else None,
        }

    # 優先挑選 Common Stock / ETP / ADR 等主要證券類型
    chosen = data[0]
    for item in data:
        sec_type2 = (item.get("securityType2") or "").upper()
        if sec_type2 in ("COMMON STOCK", "ETP", "DEPOSITARY RECEIPT"):
            chosen = item
            break

    asset_type, security_type = _map_security_type(
        chosen.get("securityType2"),
        chosen.get("securityType"),
    )

    return {
        "matched": True,
        "figi": chosen.get("figi"),
        "composite_figi": chosen.get("compositeFIGI"),
        "share_class_figi": chosen.get("shareClassFIGI"),
        "name": chosen.get("name"),
        "ticker": chosen.get("ticker"),
        "exch_code": chosen.get("exchCode"),
        "security_type_raw": chosen.get("securityType2") or chosen.get("securityType"),
        "asset_type": asset_type,
        "security_type": security_type,
    }
