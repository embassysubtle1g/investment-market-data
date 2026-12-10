from investment_market_data.api import create_app
from investment_market_data.api.fx_queries import _parse_csv_codes, _parse_csv_ints


def test_api_app_routes_registered():
    app = create_app()
    paths = {route.path for route in app.routes}
    assert "/api/health" in paths
    assert "/api/admin/verify" in paths
    assert "/api/watermark" in paths
    assert "/api/assets" in paths
    assert "/api/assets/lookup" in paths
    assert "/api/assets/register" in paths
    assert "/api/assets/seed" in paths
    assert "/api/assets/{asset_id}" in paths
    assert "/api/assets/{asset_id}/identifiers" in paths
    assert "/api/assets/{asset_id}/identifiers/{identifier_id}" in paths
    assert "/api/assets/listings/{listing_id}" in paths
    assert "/api/prices/latest" in paths
    assert "/api/prices/series" in paths
    assert "/api/corporate-actions" in paths
    assert "/api/fx/pairs" in paths
    assert "/api/fx/rates" in paths
    assert "/api/fx/series" in paths
    assert "/api/sync/daily" in paths
    assert "/api/sync/status/{job_id}" in paths
    assert "/api/sync/prices/{symbol}" in paths
    assert "/api/sync/fx" in paths

    # 確認舊的頁面客製端點與阻塞初始化端點已移除
    assert "/api/overview" not in paths
    assert "/api/assets/listings" not in paths
    assert "/api/assets/resolve" not in paths
    assert "/api/assets/{listing_id}/prices" not in paths
    assert "/api/corporate-actions/splits" not in paths
    assert "/api/fx/rate" not in paths
    assert "/api/fx" not in paths
    assert "/api/sync/initialize" not in paths
    assert "/api/sync/assets/{symbol}" not in paths
    assert "/api/sync/normalize/{symbol}" not in paths


def test_csv_query_parsers():
    assert _parse_csv_ints("1, 2, 3") == [1, 2, 3]
    assert _parse_csv_ints("") == []
    assert _parse_csv_codes("usd, twd ,eur") == ["USD", "TWD", "EUR"]
    assert _parse_csv_codes("") == []


def test_verify_sync_key_requires_configured_secret(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from investment_market_data.api.app import verify_sync_key

    monkeypatch.delenv("SYNC_API_KEY", raising=False)
    with pytest.raises(HTTPException) as exc:
        verify_sync_key("anything")
    assert exc.value.status_code == 503

    monkeypatch.setenv("SYNC_API_KEY", "top-secret")
    with pytest.raises(HTTPException) as exc_bad:
        verify_sync_key("wrong")
    assert exc_bad.value.status_code == 401

    verify_sync_key("top-secret")
