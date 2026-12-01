# Investment Market Data

獨立的金融市場資料微服務，擁有獨立的 PostgreSQL 資料庫（`market_data_db`）、FastAPI 後端（Port `8001`）與 React 管理後台（Port `5174`），並透過 HTTP API 提供商品主檔、歷史行情、公司行動與匯率服務給 [`investment-accounting-system2`](https://github.com/embassysubtle1g/investment-accounting-system2) 等系統使用。

## 核心職責

- **金融商品標準識別**：維護 `Asset`、`AssetListing`、`AssetExternalID` 三層識別結構。
- **跨資料來源匹配**：依 `ExternalID` → `Asset.isin` → `MIC + Symbol` 順序比對，衝突時拒絕自動合併。
- **歷史價格同步與標準化**：保存原始來源行情（`historical_price_sources`）與公司行動（`corporate_actions`），還原拆股／反向分割為 `as_traded` 標準價格（`historical_prices`）。
- **匯率管理與換算服務**：維護 `data_providers` 與 `exchange_rates` 時間序列，支援直接匯率、反向匯率與 USD 中轉交叉匯率查詢。
- **微服務 HTTP API 與管理後台**：對外提供批次查詢端點與視覺化管理介面（`as_traded` vs `raw` 對比、手動同步觸發）。

---

## 目錄架構

```text
investment-market-data/
├── backend/
│   ├── src/investment_market_data/   # 市場資料核心與 FastAPI 微服務 (:8001)
│   ├── tests/                        # 單元與 API 測試
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/                         # React + Vite 管理後台 (:5174)
├── docker-compose.yml                # market_data_db (:5433) + API (:8001) + Frontend (:5174)
└── .env.example
```

---

## 啟動方式

### 方法 A：Docker Compose 一鍵啟動（推薦，完全免 `sudo`）

```bash
docker compose up --build
```

會自動啟動：
- `market_data_db`（PostgreSQL 16，對外對應 Port `5433`）
- `market_data_api`（FastAPI，Port `8001`，啟動時自動建表）
- `market_data_frontend`（React 管理後台，Port `5174`）

---

### 方法 B：本機 / Codespaces 手動啟動

#### 終端機 1：設定資料庫與啟動後端（Port `8001`）

```bash
# 1) 安裝並啟動 PostgreSQL（若已安裝會自動跳過並確保服務啟動）
sudo apt-get update && sudo apt-get install -y postgresql
sudo service postgresql start

# 2) 建立 .env 並填入你自己的資料庫密碼
cp .env.example .env
# 請編輯 .env，將 DATABASE_URL 中的密碼改成你想要的密碼，例如：
# DATABASE_URL=postgresql+psycopg://postgres:你的密碼@localhost:5432/market_data_db

# 3) 安裝後端與 API 伺服器相依套件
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
print(f'DB_NAME={shlex.quote(u.database or \"market_data_db\")}')
")"
sudo -u postgres psql -v ON_ERROR_STOP=1 -c "ALTER USER \"$DB_USER\" WITH PASSWORD '$DB_PASS';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'" | grep -q 1 || sudo -u postgres psql -c "CREATE DATABASE \"$DB_NAME\";"
python3 -c "import os; from sqlalchemy import create_engine; from investment_market_data.env import load_dotenv_if_present; from investment_market_data.models import MarketDataBase; load_dotenv_if_present(); MarketDataBase.metadata.create_all(create_engine(os.environ['DATABASE_URL']))"

# 5) 啟動 FastAPI 微服務（自動讀取 .env；開 8001/docs 可看 Swagger API 文件）
investment-market-data serve --port 8001
```

#### 終端機 2：啟動前端管理介面（Port `5174`）

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

> 啟動後請開啟 **`5174` Port** 進入管理後台（直接開 `8001` 根目錄顯示 `{"detail":"Not Found"}` 屬正常現象，API 文件請看 `8001/docs`）。

---

## CLI 常用指令

已設定 `.env` 後，可直接在終端機執行同步作業：

```bash
investment-market-data init                              # 初始化全部支援商品與歷史行情
investment-market-data init --symbols AAPL 2330.TW       # 僅初始化指定代號
investment-market-data sync-asset AAPL                   # 同步單一商品主檔
investment-market-data sync-prices AAPL --period 1mo     # 同步單一商品歷史價格
investment-market-data normalize AAPL                    # 標準化單一商品歷史價格
investment-market-data sync-fx                           # 初始化全部支援匯率
```

---

## 微服務 HTTP API 一覽

- **健康檢查與總覽**：`GET /api/health`、`GET /api/overview`
- **商品查詢**：`GET /api/assets`、`GET /api/assets/listings`、`GET /api/assets/resolve`
- **價格與公司行動**：`GET /api/assets/{listing_id}/prices`、`GET /api/prices/latest`、`GET /api/prices/series`、`GET /api/corporate-actions`、`GET /api/corporate-actions/splits`
- **匯率查詢與換算**：`GET /api/fx/pairs`、`GET /api/fx`、`GET /api/fx/rate`、`GET /api/fx/rates`、`GET /api/fx/series`
- **資料同步觸發**：`POST /api/sync/initialize`、`POST /api/sync/assets/{symbol}`、`POST /api/sync/prices/{symbol}`、`POST /api/sync/normalize/{symbol}`、`POST /api/sync/fx`

---

## 測試

```bash
pip install -e "./backend[api,dev]"
cd backend && pytest -v
```
