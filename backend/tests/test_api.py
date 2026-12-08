from investment_market_data.api import create_app
from investment_market_data.api.fx_queries import _parse_csv_codes, _parse_csv_ints


def test_api_app_routes_registered():
    app = create_app()
    paths = {route.path for route in app.routes}
    assert "/api/health" in paths
    assert "/api/watermark" in paths
    assert "/api/overview" in paths
    assert "/api/assets" in paths
    assert "/api/assets/listings" in paths
    assert "/api/assets/resolve" in paths
    assert "/api/assets/{listing_id}/prices" in paths
    assert "/api/prices/latest" in paths
    assert "/api/prices/series" in paths
    assert "/api/corporate-actions" in paths
    assert "/api/corporate-actions/splits" in paths
    assert "/api/fx/pairs" in paths
    assert "/api/fx/rate" in paths
    assert "/api/fx/rates" in paths
    assert "/api/fx/series" in paths
    assert "/api/fx" in paths
    assert "/api/sync/initialize" in paths
    assert "/api/sync/fx" in paths


def test_csv_query_parsers():
    assert _parse_csv_ints("1, 2, 3") == [1, 2, 3]
    assert _parse_csv_ints("") == []
    assert _parse_csv_codes("usd, twd ,eur") == ["USD", "TWD", "EUR"]
    assert _parse_csv_codes("") == []
