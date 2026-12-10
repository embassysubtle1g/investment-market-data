from typing import Any

import httpx

TWSE_COMPANY_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
TPEX_COMPANY_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"


def lookup_twse_tpex(symbol: str, timeout: float = 10.0) -> dict[str, Any]:
    """依台股代號（.TW / .TWO）查詢證交所 / 櫃買中心官方基本資料。"""

    upper = symbol.strip().upper()
    if upper.endswith(".TW"):
        code = upper[:-3]
        url = TWSE_COMPANY_URL
        mic = "XTAI"
        market = "TWSE"
    elif upper.endswith(".TWO"):
        code = upper[:-4]
        url = TPEX_COMPANY_URL
        mic = "ROCO"
        market = "TPEX"
    else:
        return {"matched": False, "skipped": True, "reason": "non_tw_symbol"}

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            resp.raise_for_status()
            rows = resp.json()
    except Exception as exc:
        return {"matched": False, "market": market, "exchange_mic": mic, "error": str(exc)}

    if not isinstance(rows, list):
        return {"matched": False, "market": market, "exchange_mic": mic}

    for row in rows:
        if str(row.get("公司代號", "")).strip().upper() == code:
            return {
                "matched": True,
                "market": market,
                "exchange_mic": mic,
                "code": code,
                "name": row.get("英文簡稱") or row.get("公司名稱") or row.get("公司簡稱"),
                "name_zh": row.get("公司名稱"),
                "short_name_zh": row.get("公司簡稱"),
                "currency": "TWD",
                "country_code": "TW",
            }

    return {"matched": False, "market": market, "exchange_mic": mic}
