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

## 三種運作模式與啟動清單

| 模式 | 需要啟動的服務 | 資料表誰建立 | 適用情境 |
| :--- | :--- | :--- | :--- |
| **1. 合併運作** | PostgreSQL + 主系統後端 (`8000`) + 主系統前端 (`5173`) | 主系統 `alembic upgrade head` | 只想跑一個記帳系統，不需市場資料管理後台 |
| **2. 獨立運作** | PostgreSQL + 本專案後端 (`8001`) + 本專案前端 (`5174`) | 本專案 `MarketDataBase.metadata.create_all` | 單獨測試、開發或管理市場資料（不需要主系統） |
| **3. 混合運作** | 同一座 PostgreSQL + 主系統 (`8000`/`5173`) + 本專案 (`8001`/`5174`) | 主系統 `alembic upgrade head` | 主系統專心記帳與算績效，本專案專心管行情與除錯 |

---

### 模式 1：合併運作（Embedded，內嵌於 `investment-accounting-system2`）

此模式把 `investment-market-data` 當成 **Python 套件**，**不需要啟動**本專案的 `serve` 或 `frontend`。

1. **要啟動的東西**：
   - PostgreSQL 資料庫（由主系統的 `alembic upgrade head` 建表）
   - `investment-accounting-system2` 後端（預設 port `8000`）
   - `investment-accounting-system2` 前端（預設 port `5173`）
2. **內部運作方式**：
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

---

### 模式 2：獨立運作（Standalone，只跑 `investment-market-data`）

此模式**不需要** `investment-accounting-system2`，適合在獨立的 Codespace 或本機單獨測試市場資料與前端管理後台。

1. **要啟動的東西**：
   - PostgreSQL 資料庫（若為全新空資料庫，需先執行一次 `create_all` 建表）
   - `investment-market-data` FastAPI 後端（預設 port `8001`）
   - `investment-market-data` React 前端（預設 port `5174`）

2. **最快啟動方式（推薦，使用 Docker Compose，完全免 `sudo`）**：

```bash
docker compose up --build
```
（會自動啟動 `market_data_db` PostgreSQL、`8001` API 與 `5174` 管理後台，並自動建表！）

3. **手動啟動步驟（不使用 Docker 時）**：

```bash
# --- 終端機 1：安裝／設定資料庫與啟動後端 (port 8001) ---
# 1) 安裝並啟動 PostgreSQL（若已安裝會自動跳過並確保服務啟動）
sudo apt-get update && sudo apt-get install -y postgresql
sudo service postgresql start

# 2) 建立 .env 並填入你自己的資料庫密碼
cp .env.example .env
# 請編輯 .env，將 DATABASE_URL 中的密碼改成你想要的密碼，例如：
# DATABASE_URL=postgresql+psycopg://postgres:你的密碼@localhost:5432/investment_db

# 3) 安裝套件（含 API 伺服器依賴）
python3 -m venv .venv && source .venv/bin/activate
pip install -e "./backend[api,dev]"

# 4) 自動讀取 .env 設定 PostgreSQL 密碼、建立資料庫與資料表（全新資料庫執行一次即可）
eval "$(python3 -c "
import os, shlex
from sqlalchemy.engine import make_url
from investment_market_data.env import load_dotenv_if_present
load_dotenv_if_present()
u = make_url(os.environ['DATABASE_URL'])
print(f'DB_USER={shlex.quote(u.username or \"postgres\")}')
print(f'DB_PASS={shlex.quote(u.password or \"\")}')
print(f'DB_NAME={shlex.quote(u.database or \"investment_db\")}')
")"
sudo -u postgres psql -v ON_ERROR_STOP=1 -c "ALTER USER \"$DB_USER\" WITH PASSWORD '$DB_PASS';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'" | grep -q 1 || sudo -u postgres psql -c "CREATE DATABASE \"$DB_NAME\";"
python3 -c "import os; from sqlalchemy import create_engine; from investment_market_data.env import load_dotenv_if_present; from investment_market_data.models import MarketDataBase; load_dotenv_if_present(); MarketDataBase.metadata.create_all(create_engine(os.environ['DATABASE_URL']))"

# 5) 啟動 FastAPI 後端（開 8001/docs 可看 API 文件，不要開 8001 根目錄）
investment-market-data serve --port 8001
```

```bash
# --- 終端機 2：啟動前端管理介面 (port 5174) ---
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

> 啟動後請開啟 **`5174` Port** 進入前端管理介面；若直接開 `8001` 根目錄顯示 `{"detail":"Not Found"}` 屬正常現象（`8001` 為純 API 伺服器）。

3. **純 CLI 執行（不開前端與 API 時）**：

```bash
export DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/investment_db"

investment-market-data init                              # 初始化全部支援商品與歷史行情
investment-market-data init --symbols AAPL 2330.TW       # 僅初始化指定代號
investment-market-data sync-asset AAPL                   # 同步單一商品主檔
investment-market-data sync-prices AAPL --period 1mo     # 同步單一商品歷史價格
investment-market-data normalize AAPL                    # 標準化單一商品歷史價格
investment-market-data sync-fx                           # 初始化全部支援匯率
```

---

### 模式 3：混合運作（Hybrid，主系統 + 管理後台共用同一座資料庫）

這是兼顧**效能**與**管理便利性**的推薦模式：兩套系統共用同一座 PostgreSQL，主系統專心處理帳戶交易與績效計算，市場資料管理後台專心監控行情品質與執行補抓。

1. **要啟動的東西（共 5 個元件，全部連向同一座 PostgreSQL）**：
   - **PostgreSQL 資料庫**（資料表由主系統 `alembic upgrade head` 建立即可，**不需**再執行 `create_all`）
   - **`investment-accounting-system2` 後端**（port `8000`）
   - **`investment-accounting-system2` 前端**（port `5173`）
   - **`investment-market-data` 後端**（port `8001`，`DATABASE_URL` 指向主系統同一座資料庫）
   - **`investment-market-data` 前端**（port `5174`）

2. **啟動方式**：
   - 主系統照原本方式啟動 `8000` 與 `5173`。
   - 本專案設定與主系統相同的 `DATABASE_URL` 後，啟動 `investment-market-data serve --port 8001` 與 `frontend`（`5174`）。
   - 兩邊讀寫相同的 `assets`、`historical_prices`、`exchange_rates` 等資料表，在 `5174` 同步完的行情，主系統 `5173` 立刻看得到。

---

## 測試

```bash
pip install -e "./backend[api,dev]"
cd backend && pytest -v
```
