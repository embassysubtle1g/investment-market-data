"""Market Data 獨立 HTTP API 模組（供管理後台與未來微服務化使用）。"""

from investment_market_data.api.app import app, create_app

__all__ = ["app", "create_app"]
