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

    jobs: list[dict[str, Any]] = []
    if isin:
        base_job = {"idType": "ID_ISIN", "idValue": isin.strip().upper()}
        if mic_code:
            jobs.append({**base_job, "micCode": mic_code.strip().upper()})
        jobs.append(base_job)
    else:
        ticker_val = _strip_exchange_suffix(symbol)
        base_job = {"idType": "TICKER", "idValue": ticker_val}
        if mic_code:
            jobs.append({**base_job, "micCode": mic_code.strip().upper()})
        if "." not in symbol or symbol.strip().upper().endswith((".A", ".B", ".C")):
            jobs.append({**base_job, "exchCode": "US"})
        jobs.append(base_job)

    data: list[dict[str, Any]] | None = None
    last_warning: str | None = None

    try:
        with httpx.Client(timeout=timeout, headers=headers) as client:
            for job in jobs:
                resp = client.post(OPENFIGI_MAPPING_URL, json=[job])
                resp.raise_for_status()
                payload = resp.json()
                if isinstance(payload, list) and payload and isinstance(payload[0], dict):
                    first_result = payload[0]
                    if first_result.get("data"):
                        data = first_result["data"]
                        break
                    last_warning = first_result.get("error") or first_result.get("warning")
    except Exception as exc:
        return {"matched": False, "error": str(exc)}

    if not data:
        return {
            "matched": False,
            "warning": last_warning,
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
