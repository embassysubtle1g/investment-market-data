from investment_market_data.api import create_app


def test_api_app_routes_registered():
    app = create_app()
    paths = {route.path for route in app.routes}
    assert "/api/health" in paths
    assert "/api/overview" in paths
    assert "/api/assets" in paths
    assert "/api/assets/{listing_id}/prices" in paths
    assert "/api/fx/pairs" in paths
    assert "/api/fx" in paths
    assert "/api/corporate-actions" in paths
    assert "/api/sync/initialize" in paths
    assert "/api/sync/fx" in paths
