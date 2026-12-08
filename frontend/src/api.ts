const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "/api";
const SYNC_API_KEY = import.meta.env.VITE_SYNC_API_KEY || "";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const extraHeaders: Record<string, string> = {};
  if (SYNC_API_KEY) {
    extraHeaders["X-Sync-Key"] = SYNC_API_KEY;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...extraHeaders,
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch {
      // ignore parse errors
    }
    throw new Error(detail);
  }

  return response.json() as Promise<T>;
}

export interface MarketOverview {
  asset_count: number;
  listing_count: number;
  provider_count: number;
  price_count: number;
  raw_price_count: number;
  corporate_action_count: number;
  fx_count: number;
  latest_price_date: string | null;
  latest_fx_date: string | null;
  supported_asset_count: number;
  supported_fx_pair_count: number;
}

export interface MarketAssetItem {
  listing_id: number | null;
  asset_id: number | null;
  symbol: string;
  name: string;
  asset_type: string;
  security_type: string;
  exchange_mic: string;
  currency: string;
  isin: string | null;
  country_code: string | null;
  is_synced: boolean;
  price_count: number;
  latest_trade_date: string | null;
  latest_close: string | null;
}

export interface PricePoint {
  trade_date: string;
  open: string | null;
  high: string | null;
  low: string | null;
  close: string;
  volume: number | null;
}

export interface CorporateActionItem {
  id: number;
  listing_id?: number;
  symbol?: string;
  asset_name?: string;
  action_type: string;
  effective_date: string | null;
  split_ratio: string | null;
  is_active: boolean;
}

export interface ListingPricesResponse {
  listing_id: number;
  symbol: string;
  name: string;
  currency: string;
  exchange_mic: string;
  price_basis: "as_traded" | "raw";
  points: PricePoint[];
  corporate_actions: CorporateActionItem[];
}

export interface FxPairItem {
  base_currency: string;
  quote_currency: string;
  count: number;
  latest_date: string | null;
  latest_rate: string | null;
}

export interface FxSeriesResponse {
  base_currency: string;
  quote_currency: string;
  points: {
    trade_date: string;
    rate: string;
    rate_type: string;
    frequency: string;
  }[];
}

interface RawAssetItem {
  listing_id: number | null;
  asset_id: number | null;
  symbol: string;
  name: string;
  asset_type: string;
  security_type: string;
  exchange_mic: string;
  currency: string;
  isin: string | null;
  country_code: string | null;
  is_primary: boolean;
  is_synced: boolean;
}

interface WatermarkResponse {
  latest_price_date: string | null;
  price_row_count: number;
  latest_fx_date: string | null;
  fx_row_count: number;
  splits_count: number;
}

export async function getOverview(): Promise<MarketOverview> {
  const [wm, assetsRes, pairsRes, actionsRes] = await Promise.all([
    request<WatermarkResponse>("/watermark"),
    request<{ items: RawAssetItem[] }>("/assets"),
    request<{ items: { base_currency: string; quote_currency: string }[] }>("/fx/pairs"),
    request<{ items: CorporateActionItem[] }>("/corporate-actions"),
  ]);

  const syncedListings = assetsRes.items.filter((a) => a.is_synced);
  const syncedAssetIds = new Set(
    syncedListings.map((a) => a.asset_id).filter((id): id is number => id !== null)
  );

  return {
    asset_count: syncedAssetIds.size,
    listing_count: syncedListings.length,
    provider_count: 1,
    price_count: wm.price_row_count,
    raw_price_count: wm.price_row_count,
    corporate_action_count: actionsRes.items.length,
    fx_count: wm.fx_row_count,
    latest_price_date: wm.latest_price_date,
    latest_fx_date: wm.latest_fx_date,
    supported_asset_count: assetsRes.items.length,
    supported_fx_pair_count: pairsRes.items.length,
  };
}

export async function getAssets(): Promise<{ items: MarketAssetItem[] }> {
  const assetsRes = await request<{ items: RawAssetItem[] }>("/assets");
  const syncedIds = assetsRes.items
    .map((a) => a.listing_id)
    .filter((id): id is number => id !== null);

  let latestMap: Record<string, { trade_date: string; close: string }> = {};
  if (syncedIds.length > 0) {
    const latestRes = await request<{
      prices: Record<string, { trade_date: string; close: string }>;
    }>(`/prices/latest?listing_ids=${syncedIds.join(",")}`);
    latestMap = latestRes.prices;
  }

  return {
    items: assetsRes.items.map((item) => {
      const latest =
        item.listing_id !== null ? latestMap[String(item.listing_id)] : undefined;
      return {
        ...item,
        price_count: 0,
        latest_trade_date: latest?.trade_date ?? null,
        latest_close: latest?.close ?? null,
      };
    }),
  };
}

export async function getListingPrices(
  listingId: number,
  priceBasis: "as_traded" | "raw" = "as_traded",
  startDate?: string
): Promise<ListingPricesResponse> {
  const params = new URLSearchParams({
    listing_ids: String(listingId),
    price_basis: priceBasis,
  });
  if (startDate) params.set("start_date", startDate);

  const [assetsRes, seriesRes, actionsRes] = await Promise.all([
    request<{ items: RawAssetItem[] }>(`/assets?listing_ids=${listingId}`),
    request<{ series: Record<string, PricePoint[]> }>(`/prices/series?${params.toString()}`),
    request<{ items: CorporateActionItem[] }>(`/corporate-actions?listing_ids=${listingId}`),
  ]);

  const meta = assetsRes.items[0];
  return {
    listing_id: listingId,
    symbol: meta?.symbol ?? "",
    name: meta?.name ?? "",
    currency: meta?.currency ?? "",
    exchange_mic: meta?.exchange_mic ?? "",
    price_basis: priceBasis,
    points: seriesRes.series[String(listingId)] ?? [],
    corporate_actions: actionsRes.items,
  };
}

export async function getFxPairs(): Promise<{ items: FxPairItem[] }> {
  const [pairsRes, wm] = await Promise.all([
    request<{ items: { base_currency: string; quote_currency: string }[] }>("/fx/pairs"),
    request<WatermarkResponse>("/watermark"),
  ]);

  const items: FxPairItem[] = await Promise.all(
    pairsRes.items.map(async (pair) => {
      try {
        const res = await request<{ rates: Record<string, string> }>(
          `/fx/rates?from_currencies=${pair.base_currency}&to_currency=${pair.quote_currency}`
        );
        return {
          base_currency: pair.base_currency,
          quote_currency: pair.quote_currency,
          count: wm.fx_row_count > 0 ? 1 : 0,
          latest_date: wm.latest_fx_date,
          latest_rate: res.rates[pair.base_currency] ?? null,
        };
      } catch {
        return {
          base_currency: pair.base_currency,
          quote_currency: pair.quote_currency,
          count: 0,
          latest_date: null,
          latest_rate: null,
        };
      }
    })
  );

  return { items };
}

export async function getFxSeries(
  baseCurrency: string,
  quoteCurrency: string,
  startDate?: string
): Promise<FxSeriesResponse> {
  const params = new URLSearchParams({
    from_currencies: baseCurrency,
    to_currency: quoteCurrency,
  });
  if (startDate) params.set("start_date", startDate);

  const res = await request<{
    series: Record<string, { trade_date: string; rate: string }[]>;
  }>(`/fx/series?${params.toString()}`);

  const rawPoints = res.series[baseCurrency.toUpperCase()] ?? [];
  return {
    base_currency: baseCurrency.toUpperCase(),
    quote_currency: quoteCurrency.toUpperCase(),
    points: rawPoints.map((pt) => ({
      trade_date: pt.trade_date,
      rate: pt.rate,
      rate_type: "mid",
      frequency: "daily",
    })),
  };
}

export async function getCorporateActions(): Promise<{
  items: CorporateActionItem[];
}> {
  const [actionsRes, assetsRes] = await Promise.all([
    request<{ items: CorporateActionItem[] }>("/corporate-actions"),
    request<{ items: RawAssetItem[] }>("/assets"),
  ]);

  const byListing = new Map<number, RawAssetItem>();
  for (const a of assetsRes.items) {
    if (a.listing_id !== null) byListing.set(a.listing_id, a);
  }

  return {
    items: actionsRes.items.map((ca) => {
      const asset =
        ca.listing_id !== undefined ? byListing.get(ca.listing_id) : undefined;
      return {
        ...ca,
        symbol: asset?.symbol,
        asset_name: asset?.name,
      };
    }),
  };
}

export function triggerDailySync(period: string = "5d") {
  return request<Record<string, unknown>>("/sync/daily", {
    method: "POST",
    body: JSON.stringify({ period }),
  });
}

export function triggerSyncPrices(symbol: string, period: string = "1mo") {
  return request<Record<string, unknown>>(
    `/sync/prices/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`,
    { method: "POST" }
  );
}

export function triggerSyncFx(
  baseCurrency?: string,
  quoteCurrency?: string,
  period: string = "5d"
) {
  return request<Record<string, unknown>>("/sync/fx", {
    method: "POST",
    body: JSON.stringify({
      base_currency: baseCurrency ?? null,
      quote_currency: quoteCurrency ?? null,
      period,
    }),
  });
}
