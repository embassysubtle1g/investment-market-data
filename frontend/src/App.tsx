import { useEffect, useState } from "react";
import {
  getAssets,
  getCorporateActions,
  getFxPairs,
  getFxSeries,
  getListingPrices,
  getOverview,
  triggerInitialize,
  triggerNormalizePrices,
  triggerSyncAsset,
  triggerSyncFx,
  triggerSyncPrices,
  type CorporateActionItem,
  type FxPairItem,
  type FxSeriesResponse,
  type ListingPricesResponse,
  type MarketAssetItem,
  type MarketOverview,
} from "./api";

type TabKey = "overview" | "assets" | "fx" | "actions";
type PeriodKey = "1M" | "6M" | "1Y" | "5Y" | "ALL";

const PERIODS: { key: PeriodKey; label: string }[] = [
  { key: "1M", label: "1M" },
  { key: "6M", label: "6M" },
  { key: "1Y", label: "1Y" },
  { key: "5Y", label: "5Y" },
  { key: "ALL", label: "全部" },
];

const SYNC_PERIODS = [
  { value: "1mo", label: "近 1 個月 (1mo)" },
  { value: "3mo", label: "近 3 個月 (3mo)" },
  { value: "6mo", label: "近 6 個月 (6mo)" },
  { value: "1y", label: "近 1 年 (1y)" },
  { value: "2y", label: "近 2 年 (2y)" },
  { value: "5y", label: "近 5 年 (5y)" },
  { value: "10y", label: "近 10 年 (10y)" },
  { value: "max", label: "全部歷史 (max)" },
];

function getPeriodStartDate(period: PeriodKey): string | undefined {
  if (period === "ALL") return undefined;
  const d = new Date();
  if (period === "1M") d.setMonth(d.getMonth() - 1);
  else if (period === "6M") d.setMonth(d.getMonth() - 6);
  else if (period === "1Y") d.setFullYear(d.getFullYear() - 1);
  else if (period === "5Y") d.setFullYear(d.getFullYear() - 5);
  return d.toISOString().slice(0, 10);
}

interface SimpleChartPoint {
  date: string;
  value: number;
  label: string;
}

function InteractiveLineChart({
  points,
  unitLabel,
}: {
  points: SimpleChartPoint[];
  unitLabel: string;
}) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  if (points.length === 0) {
    return <p style={{ color: "#64748b", fontSize: "13px" }}>目前區間尚無資料。</p>;
  }

  const values = points.map((p) => p.value);
  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const range = maxVal - minVal || 1;

  const coords = points.map((p, idx) => ({
    x: points.length > 1 ? (idx / (points.length - 1)) * 1000 : 500,
    y: 180 - ((p.value - minVal) / range) * 160,
    point: p,
  }));

  const polyline = coords.map((c) => `${c.x},${c.y}`).join(" ");
  const active =
    hoveredIdx !== null && coords[hoveredIdx]
      ? coords[hoveredIdx]
      : coords[coords.length - 1];

  return (
    <>
      <div className="chart-info">
        <span>日期：{active.point.date}</span>
        <span>
          {unitLabel}：{active.point.label}
        </span>
        <span>區間筆數：{points.length}</span>
      </div>
      <div
        className="chart-box"
        style={{ position: "relative" }}
        onMouseLeave={() => setHoveredIdx(null)}
      >
        <div style={{ position: "relative" }}>
          <svg
            viewBox="0 0 1000 200"
            preserveAspectRatio="none"
            onMouseMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const relX = Math.max(
                0,
                Math.min(1, (e.clientX - rect.left) / rect.width)
              );
              setHoveredIdx(
                Math.round(relX * Math.max(0, coords.length - 1))
              );
            }}
          >
            <polyline
              fill="none"
              stroke="#2563eb"
              strokeWidth="2.5"
              points={polyline}
            />
            <line
              x1={active.x}
              y1="0"
              x2={active.x}
              y2="200"
              stroke="#64748b"
              strokeWidth="1"
              strokeDasharray="4 4"
            />
          </svg>
          <div
            style={{
              position: "absolute",
              left: `${(active.x / 1000) * 100}%`,
              top: `${(active.y / 200) * 100}%`,
              width: "10px",
              height: "10px",
              borderRadius: "50%",
              backgroundColor: "#2563eb",
              border: "2px solid #ffffff",
              boxShadow: "0 1px 3px rgba(0,0,0,0.25)",
              transform: "translate(-50%, -50%)",
              pointerEvents: "none",
            }}
          />
        </div>
        <div className="chart-dates">
          <span>{points[0].date}</span>
          <span>{points[points.length - 1].date}</span>
        </div>
      </div>
    </>
  );
}

export default function App() {
  const [tab, setTab] = useState<TabKey>("overview");
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [assets, setAssets] = useState<MarketAssetItem[]>([]);
  const [fxPairs, setFxPairs] = useState<FxPairItem[]>([]);
  const [actions, setActions] = useState<CorporateActionItem[]>([]);

  const [assetFilter, setAssetFilter] = useState("");
  const [selectedAsset, setSelectedAsset] = useState<MarketAssetItem | null>(
    null
  );
  const [priceBasis, setPriceBasis] = useState<"as_traded" | "raw">(
    "as_traded"
  );
  const [pricePeriod, setPricePeriod] = useState<PeriodKey>("1Y");
  const [priceData, setPriceData] = useState<ListingPricesResponse | null>(
    null
  );

  const [selectedFxPair, setSelectedFxPair] = useState<{
    base: string;
    quote: string;
  }>({ base: "USD", quote: "TWD" });
  const [fxPeriod, setFxPeriod] = useState<PeriodKey>("1Y");
  const [fxData, setFxData] = useState<FxSeriesResponse | null>(null);
  const [syncPeriod, setSyncPeriod] = useState("5y");

  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<{
    type: "ok" | "error";
    text: string;
  } | null>(null);

  async function refreshAll() {
    try {
      const [ov, as, fx, ca] = await Promise.all([
        getOverview(),
        getAssets(),
        getFxPairs(),
        getCorporateActions(),
      ]);
      setOverview(ov);
      setAssets(as.items);
      setFxPairs(fx.items);
      setActions(ca.items);
      if (!selectedAsset) {
        const firstSynced = as.items.find((i) => i.listing_id !== null);
        if (firstSynced) setSelectedAsset(firstSynced);
      }
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "無法載入市場資料",
      });
    }
  }

  useEffect(() => {
    refreshAll();
  }, []);

  useEffect(() => {
    if (!selectedAsset?.listing_id) {
      setPriceData(null);
      return;
    }
    let active = true;
    getListingPrices(
      selectedAsset.listing_id,
      priceBasis,
      getPeriodStartDate(pricePeriod)
    )
      .then((res) => {
        if (active) setPriceData(res);
      })
      .catch((err) => {
        if (active) {
          setNotice({
            type: "error",
            text: err instanceof Error ? err.message : "無法載入歷史價格",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [selectedAsset?.listing_id, priceBasis, pricePeriod]);

  useEffect(() => {
    let active = true;
    getFxSeries(
      selectedFxPair.base,
      selectedFxPair.quote,
      getPeriodStartDate(fxPeriod)
    )
      .then((res) => {
        if (active) setFxData(res);
      })
      .catch((err) => {
        if (active) {
          setNotice({
            type: "error",
            text: err instanceof Error ? err.message : "無法載入匯率走勢",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [selectedFxPair.base, selectedFxPair.quote, fxPeriod]);

  async function runSync(label: string, fn: () => Promise<unknown>) {
    setBusyAction(label);
    setNotice(null);
    try {
      await fn();
      await refreshAll();
      setNotice({ type: "ok", text: `${label} 完成` });
    } catch (err) {
      setNotice({
        type: "error",
        text: `${label} 失敗：${err instanceof Error ? err.message : "未知錯誤"}`,
      });
    } finally {
      setBusyAction(null);
    }
  }

  const filteredAssets = assets.filter((item) => {
    const q = assetFilter.trim().toLowerCase();
    if (!q) return true;
    return (
      item.symbol.toLowerCase().includes(q) ||
      item.name.toLowerCase().includes(q) ||
      item.currency.toLowerCase().includes(q)
    );
  });

  const priceChartPoints: SimpleChartPoint[] = (priceData?.points ?? []).map(
    (p) => ({
      date: p.trade_date,
      value: Number(p.close),
      label: `${Number(p.close).toLocaleString("zh-TW", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 4,
      })} ${priceData?.currency ?? ""}`,
    })
  );

  const fxChartPoints: SimpleChartPoint[] = (fxData?.points ?? []).map(
    (p) => ({
      date: p.trade_date,
      value: Number(p.rate),
      label: Number(p.rate).toFixed(4),
    })
  );

  return (
    <div className="layout">
      <header className="header">
        <div>
          <div className="eyebrow">INVESTMENT MARKET DATA CONSOLE</div>
          <h1>市場資料管理與行情監控後台</h1>
          <p>
            管理商品主檔、歷史股價標準化（as_traded / raw）、公司行動與匯率同步狀態
          </p>
        </div>
        <div className="actions-row">
          <button
            className="btn-secondary"
            onClick={() => refreshAll()}
            disabled={busyAction !== null}
          >
            重新整理
          </button>
        </div>
      </header>

      <nav className="tabs">
        <button
          className={`tab-btn ${tab === "overview" ? "active" : ""}`}
          onClick={() => setTab("overview")}
        >
          總覽與同步
        </button>
        <button
          className={`tab-btn ${tab === "assets" ? "active" : ""}`}
          onClick={() => setTab("assets")}
        >
          商品與行情
        </button>
        <button
          className={`tab-btn ${tab === "fx" ? "active" : ""}`}
          onClick={() => setTab("fx")}
        >
          匯率監控
        </button>
        <button
          className={`tab-btn ${tab === "actions" ? "active" : ""}`}
          onClick={() => setTab("actions")}
        >
          公司行動
        </button>
      </nav>

      {notice && (
        <div
          className={`notice ${
            notice.type === "error" ? "notice-error" : "notice-ok"
          }`}
        >
          {notice.text}
        </div>
      )}

      {tab === "overview" && (
        <>
          <section className="kpi-grid">
            <div className="kpi-card">
              <span>已同步商品 / 支援清單</span>
              <strong>
                {overview
                  ? `${overview.asset_count} / ${overview.supported_asset_count}`
                  : "-"}
              </strong>
              <small>掛牌商品數：{overview?.listing_count ?? "-"}</small>
            </div>
            <div className="kpi-card">
              <span>標準化股價 (as_traded)</span>
              <strong>{overview?.price_count.toLocaleString() ?? "-"}</strong>
              <small>最新交易日：{overview?.latest_price_date ?? "無資料"}</small>
            </div>
            <div className="kpi-card">
              <span>原始來源行情 (raw)</span>
              <strong>{overview?.raw_price_count.toLocaleString() ?? "-"}</strong>
              <small>資料供應商數：{overview?.provider_count ?? "-"}</small>
            </div>
            <div className="kpi-card">
              <span>匯率資料筆數</span>
              <strong>{overview?.fx_count.toLocaleString() ?? "-"}</strong>
              <small>
                最新匯率日：{overview?.latest_fx_date ?? "無資料"}（支援{" "}
                {overview?.supported_fx_pair_count ?? "-"} 組）
              </small>
            </div>
            <div className="kpi-card">
              <span>公司行動紀錄</span>
              <strong>{overview?.corporate_action_count ?? "-"}</strong>
              <small>拆股 / 反分割事件</small>
            </div>
          </section>

          <section className="card">
            <div className="card-header">
              <h2>批次同步操作</h2>
            </div>
            <p style={{ marginTop: 0, color: "#475569", fontSize: "14px" }}>
              可直接透過獨立 API 觸發市場資料初始化與匯率更新（對應 `initialize_market_data` 與 `initialize_fx_rates`）。
            </p>
            <div className="actions-row">
              <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "13px", color: "#334155" }}>
                <span>同步區間</span>
                <select
                  className="input"
                  style={{ minWidth: "150px", padding: "6px 10px" }}
                  value={syncPeriod}
                  onChange={(e) => setSyncPeriod(e.target.value)}
                  disabled={busyAction !== null}
                >
                  {SYNC_PERIODS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="btn-primary"
                disabled={busyAction !== null}
                onClick={() =>
                  runSync(`初始化全部商品與歷史行情 (${syncPeriod})`, () =>
                    triggerInitialize(syncPeriod)
                  )
                }
              >
                {busyAction === `初始化全部商品與歷史行情 (${syncPeriod})`
                  ? "同步中..."
                  : `初始化全部商品與行情 (${syncPeriod})`}
              </button>
              <button
                className="btn-secondary"
                disabled={busyAction !== null}
                onClick={() =>
                  runSync(`初始化全部支援匯率 (${syncPeriod})`, () =>
                    triggerSyncFx(undefined, undefined, syncPeriod)
                  )
                }
              >
                {busyAction === `初始化全部支援匯率 (${syncPeriod})`
                  ? "同步中..."
                  : `初始化全部支援匯率 (${syncPeriod})`}
              </button>
            </div>
          </section>
        </>
      )}

      {tab === "assets" && (
        <>
          <section className="card">
            <div className="card-header">
              <h2>支援商品與掛牌清單</h2>
              <div className="actions-row">
                <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "13px", color: "#334155" }}>
                  <span>抓價區間</span>
                  <select
                    className="input"
                    style={{ minWidth: "140px", padding: "6px 10px" }}
                    value={syncPeriod}
                    onChange={(e) => setSyncPeriod(e.target.value)}
                    disabled={busyAction !== null}
                  >
                    {SYNC_PERIODS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
                <input
                  className="input"
                  placeholder="搜尋代號、名稱或幣別..."
                  value={assetFilter}
                  onChange={(e) => setAssetFilter(e.target.value)}
                />
              </div>
            </div>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>代號</th>
                    <th>名稱</th>
                    <th>MIC</th>
                    <th>幣別</th>
                    <th>狀態</th>
                    <th>股價筆數</th>
                    <th>最新收盤價</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAssets.map((item) => (
                    <tr key={`${item.exchange_mic}-${item.symbol}`}>
                      <td>
                        <strong>{item.symbol}</strong>
                      </td>
                      <td>{item.name}</td>
                      <td>{item.exchange_mic}</td>
                      <td>{item.currency}</td>
                      <td>
                        <span
                          className={`badge ${
                            item.is_synced ? "badge-green" : "badge-slate"
                          }`}
                        >
                          {item.is_synced ? "已同步" : "未同步"}
                        </span>
                      </td>
                      <td>{item.price_count.toLocaleString()}</td>
                      <td>
                        {item.latest_close
                          ? `${Number(item.latest_close).toLocaleString("zh-TW", {
                              maximumFractionDigits: 4,
                            })} (${item.latest_trade_date})`
                          : "-"}
                      </td>
                      <td>
                        <div className="actions-row">
                          <button
                            className="btn-secondary"
                            disabled={busyAction !== null}
                            onClick={() =>
                              runSync(`同步主檔 ${item.symbol}`, () =>
                                triggerSyncAsset(item.symbol)
                              )
                            }
                          >
                            主檔
                          </button>
                          <button
                            className="btn-secondary"
                            disabled={busyAction !== null || !item.is_synced}
                            onClick={() =>
                              runSync(`抓取股價 ${item.symbol} (${syncPeriod})`, () =>
                                triggerSyncPrices(item.symbol, syncPeriod)
                              )
                            }
                          >
                            抓股價
                          </button>
                          <button
                            className="btn-secondary"
                            disabled={busyAction !== null || !item.is_synced}
                            onClick={() =>
                              runSync(`標準化 ${item.symbol}`, () =>
                                triggerNormalizePrices(item.symbol)
                              )
                            }
                          >
                            標準化
                          </button>
                          {item.listing_id !== null && (
                            <button
                              className={`btn-secondary ${
                                selectedAsset?.listing_id === item.listing_id
                                  ? "active"
                                  : ""
                              }`}
                              onClick={() => setSelectedAsset(item)}
                            >
                              走勢圖
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {selectedAsset?.listing_id && (
            <section className="card">
              <div className="card-header">
                <div>
                  <h2>
                    {selectedAsset.symbol} — {selectedAsset.name}
                  </h2>
                </div>
                <div className="actions-row">
                  <button
                    className={`btn-secondary ${
                      priceBasis === "as_traded" ? "active" : ""
                    }`}
                    onClick={() => setPriceBasis("as_traded")}
                  >
                    as_traded（標準化）
                  </button>
                  <button
                    className={`btn-secondary ${
                      priceBasis === "raw" ? "active" : ""
                    }`}
                    onClick={() => setPriceBasis("raw")}
                  >
                    raw（原始來源）
                  </button>
                </div>
              </div>

              <div className="actions-row" style={{ marginBottom: "12px" }}>
                {PERIODS.map((p) => (
                  <button
                    key={p.key}
                    className={`btn-secondary ${
                      pricePeriod === p.key ? "active" : ""
                    }`}
                    onClick={() => setPricePeriod(p.key)}
                  >
                    {p.label}
                  </button>
                ))}
              </div>

              <InteractiveLineChart
                points={priceChartPoints}
                unitLabel="收盤價"
              />
            </section>
          )}
        </>
      )}

      {tab === "fx" && (
        <>
          <section className="card">
            <div className="card-header">
              <h2>匯率幣別對狀態</h2>
              <div className="actions-row">
                <select
                  className="input"
                  style={{ minWidth: "140px", padding: "6px 10px" }}
                  value={syncPeriod}
                  onChange={(e) => setSyncPeriod(e.target.value)}
                  disabled={busyAction !== null}
                >
                  {SYNC_PERIODS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <button
                  className="btn-primary"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runSync(
                      `同步匯率 ${selectedFxPair.base}/${selectedFxPair.quote} (${syncPeriod})`,
                      () =>
                        triggerSyncFx(
                          selectedFxPair.base,
                          selectedFxPair.quote,
                          syncPeriod
                        )
                    )
                  }
                >
                  同步 {selectedFxPair.base}/{selectedFxPair.quote} ({syncPeriod})
                </button>
              </div>
            </div>

            <div className="actions-row" style={{ marginBottom: "14px" }}>
              {fxPairs.map((pair) => {
                const isSelected =
                  pair.base_currency === selectedFxPair.base &&
                  pair.quote_currency === selectedFxPair.quote;
                return (
                  <button
                    key={`${pair.base_currency}-${pair.quote_currency}`}
                    className={`btn-secondary ${isSelected ? "active" : ""}`}
                    onClick={() =>
                      setSelectedFxPair({
                        base: pair.base_currency,
                        quote: pair.quote_currency,
                      })
                    }
                  >
                    {pair.base_currency}/{pair.quote_currency}
                    {pair.latest_rate
                      ? ` (${Number(pair.latest_rate).toFixed(2)})`
                      : " (未同步)"}
                  </button>
                );
              })}
            </div>

            <div className="actions-row" style={{ marginBottom: "12px" }}>
              {PERIODS.map((p) => (
                <button
                  key={p.key}
                  className={`btn-secondary ${
                    fxPeriod === p.key ? "active" : ""
                  }`}
                  onClick={() => setFxPeriod(p.key)}
                >
                  {p.label}
                </button>
              ))}
            </div>

            <InteractiveLineChart
              points={fxChartPoints}
              unitLabel={`${selectedFxPair.base}/${selectedFxPair.quote}`}
            />
          </section>
        </>
      )}

      {tab === "actions" && (
        <section className="card">
          <div className="card-header">
            <h2>公司行動紀錄（拆股 / 反分割）</h2>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>代號</th>
                  <th>商品名稱</th>
                  <th>類型</th>
                  <th>生效日</th>
                  <th>分割比例</th>
                  <th>狀態</th>
                </tr>
              </thead>
              <tbody>
                {actions.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ color: "#64748b" }}>
                      目前尚無公司行動紀錄
                    </td>
                  </tr>
                ) : (
                  actions.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <strong>{a.symbol ?? "-"}</strong>
                      </td>
                      <td>{a.asset_name ?? "-"}</td>
                      <td>{a.action_type}</td>
                      <td>{a.effective_date ?? "-"}</td>
                      <td>{a.split_ratio ?? "-"}</td>
                      <td>
                        <span
                          className={`badge ${
                            a.is_active ? "badge-green" : "badge-slate"
                          }`}
                        >
                          {a.is_active ? "啟用中" : "已停用"}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
