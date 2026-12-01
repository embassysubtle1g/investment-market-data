# Investment Market Data

專門負責金融市場資料管理的獨立模組，提供給 [`investment-accounting-system2`](https://github.com/embassysubtle1g/investment-accounting-system2) 使用。

## 核心職責

- **金融商品標準識別**：維護 `Asset`、`AssetListing`、`AssetExternalID` 三層識別結構。
- **跨資料來源匹配**：依 `ExternalID` → `Asset.isin` → `MIC + Symbol` 順序比對，衝突時拒絕自動合併。
- **歷史價格同步與標準化**：保存原始來源行情（`historical_price_sources`）與公司行動（`corporate_actions`），還原拆股／反向分割為 `as_traded` 標準價格（`historical_prices`）。
- **資料供應商與匯率基礎**：包含 `data_providers` 與 `exchange_rates` 模型定義。

> 本模組**不負責**使用者帳戶、交易紀錄、持倉計算與 XIRR 績效；正式環境亦不需獨立部署第二套伺服器，可由 `investment-accounting-system2` 直接引用並共用同一座 PostgreSQL 資料庫。

---

## 安裝方式

### 開發環境（與主系統並列開發）

```bash
pip install -e /path/to/investment-market-data
```

### 或直接從 GitHub 安裝

```bash
pip install "investment-market-data @ git+https://github.com/embassysubtle1g/investment-market-data.git"
```

---

## 執行模式

### 1. 整合式（由 `investment-accounting-system2` 呼叫）

主系統直接傳入自身的 `Session` 與 `MarketDataModels(...)`（對應主系統已由 Alembic 管理的 ORM Models）：

```python
from investment_market_data import MarketDataModels, initialize_market_data
from app.models import (
    Asset,
    AssetExternalID,
    AssetListing,
    CorporateAction,
    HistoricalPrice,
    HistoricalPriceSource,
)

models = MarketDataModels(
    Asset=Asset,
    AssetListing=AssetListing,
    AssetExternalID=AssetExternalID,
    CorporateAction=CorporateAction,
    HistoricalPriceSource=HistoricalPriceSource,
    HistoricalPrice=HistoricalPrice,
)

result = initialize_market_data(db, models=models)
```

### 2. 獨立式（CLI 執行更新作業）

設定環境變數 `DATABASE_URL` 後即可獨立執行：

```bash
export DATABASE_URL="postgresql+psycopg://postgres:你的密碼@localhost:5432/investment_db"

# 初始化全部支援商品與歷史行情
investment-market-data init

# 僅初始化指定代號
investment-market-data init --symbols AAPL 2330.TW --period 1y

# 單獨同步商品主檔／歷史價格／標準化
investment-market-data sync-asset AAPL
investment-market-data sync-prices AAPL --period 1mo
investment-market-data normalize AAPL
```

### 3. 獨立管理後台（FastAPI + React 前端）

可連接共用或獨立 PostgreSQL 資料庫，提供商品管理、標準化行情對比（`as_traded` vs `raw`）、匯率監控與手動同步介面，同時預留唯讀行情查詢 API（`/api/assets`、`/api/fx`）以便未來朝向微服務化擴充：

```bash
# 安裝 API 伺服器相依套件並啟動後端（預設 port 8001）
pip install -e ".[api]"
export DATABASE_URL="postgresql+psycopg://postgres:你的密碼@localhost:5432/investment_db"
investment-market-data serve --port 8001

# 啟動前端管理介面（預設 port 5174）
cd frontend
npm install
npm run dev
```

---

## 測試

```bash
pip install -e ".[api,dev]"
pytest -v
```
