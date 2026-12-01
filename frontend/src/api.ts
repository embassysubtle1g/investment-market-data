const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "/api";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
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

export function getOverview() {
  return request<MarketOverview>("/overview");
}

export function getAssets() {
  return request<{ items: MarketAssetItem[] }>("/assets");
}

export function getListingPrices(
  listingId: number,
  priceBasis: "as_traded" | "raw" = "as_traded",
  startDate?: string
) {
  const params = new URLSearchParams({ price_basis: priceBasis });
  if (startDate) params.set("start_date", startDate);
  return request<ListingPricesResponse>(
    `/assets/${listingId}/prices?${params.toString()}`
  );
}

export function getFxPairs() {
  return request<{ items: FxPairItem[] }>("/fx/pairs");
}

export function getFxSeries(
  baseCurrency: string,
  quoteCurrency: string,
  startDate?: string
) {
  const params = new URLSearchParams({
    base_currency: baseCurrency,
    quote_currency: quoteCurrency,
  });
  if (startDate) params.set("start_date", startDate);
  return request<FxSeriesResponse>(`/fx?${params.toString()}`);
}

export function getCorporateActions() {
  return request<{ items: CorporateActionItem[] }>("/corporate-actions");
}

export function triggerInitialize(period: string = "max") {
  return request<Record<string, unknown>>("/sync/initialize", {
    method: "POST",
    body: JSON.stringify({ period }),
  });
}

export function triggerSyncAsset(symbol: string) {
  return request<Record<string, unknown>>(
    `/sync/assets/${encodeURIComponent(symbol)}`,
    { method: "POST" }
  );
}

export function triggerSyncPrices(symbol: string, period: string = "1mo") {
  return request<Record<string, unknown>>(
    `/sync/prices/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`,
    { method: "POST" }
  );
}

export function triggerNormalizePrices(symbol: string) {
  return request<Record<string, unknown>>(
    `/sync/normalize/${encodeURIComponent(symbol)}`,
    { method: "POST" }
  );
}

export function triggerSyncFx(
  baseCurrency?: string,
  quoteCurrency?: string,
  period: string = "max"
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
