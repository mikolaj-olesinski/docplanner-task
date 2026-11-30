import { formatNumber, intlLocale, t } from "./locale";

export interface ListingSummary {
  id: number;
  title: string;
  city: string | null;
  district: string | null;
  pricePln: number | null;
  pricePerM2Pln: number | null;
  areaM2: number | null;
  rooms: number | null;
  floor: number | null;
  market: "primary" | "secondary" | null;
  publishedAt: string | null;
  mainPhoto: Photo | string | null;
  authorName?: string | null;
}

export interface Photo {
  url: string;
  sourceUrl: string | null;
}

export interface Features {
  balcony: boolean | null;
  parking: boolean | null;
  elevator: boolean | null;
  monthlyFeePln: number | null;
  condition: "toRenovate" | "good" | "renovated" | "new" | null;
  highlights: { label: string; value: string }[];
}

export interface MapPoint {
  id: number;
  title: string;
  latitude: number;
  longitude: number;
  pricePln: number | null;
  areaM2: number | null;
  rooms: number | null;
}

export interface ListingDetail extends ListingSummary {
  latitude: number | null;
  longitude: number | null;
  description: string | null;
  advertiserType: string | null;
  source: string;
  sourceUrl: string | null;
  photos: Photo[];
  // Filled by the LLM worker; both are null until the offer has been processed.
  descriptionMarkdown?: string | null;
  features?: Features | null;
}

export interface Page {
  items: ListingSummary[];
  page: number;
  pageSize: number;
  totalItems: number;
  totalPages: number;
}

export interface Range {
  min: number | null;
  max: number | null;
}

export interface Filters {
  cities: string[];
  districts: { city: string; district: string }[];
  pricePln: Range;
  areaM2: Range;
  rooms: Range;
  hasAmenityFilters: boolean;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, options: { params?: Record<string, string>; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const { params, body, signal } = options;
  const query = params && Object.keys(params).length ? `?${new URLSearchParams(params)}` : "";
  const response = await fetch(`/api${path}${query}`, {
    method,
    signal,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, problem?.detail ?? problem?.title ?? t("Nie udało się pobrać danych.", "Could not load the data."));
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

const get = <T>(path: string, params?: Record<string, string>, signal?: AbortSignal) => request<T>("GET", path, { params, signal });

export const getListings = (params: Record<string, string>, signal?: AbortSignal) =>
  get<Page>("/listings", params, signal);
export const getMap = (params: Record<string, string>, signal?: AbortSignal) =>
  get<MapPoint[]>("/listings/map", params, signal);
export const getListing = (id: string, signal?: AbortSignal) => get<ListingDetail>(`/listings/${id}`, undefined, signal);
export const getFilters = () => get<Filters>("/listings/filters");

// The contract says a photo is { url, sourceUrl }; a bare string is tolerated.
export const photoUrl = (photo: Photo | string | null | undefined) =>
  photo == null ? null : typeof photo === "string" ? photo : photo.url;

const currency = (v: number) => formatNumber(v, { style: "currency", currency: "PLN", maximumFractionDigits: 0 });
export const formatPrice = (v: number | null) => (v == null ? t("Cena na zapytanie", "Price on request") : currency(v));
export const formatArea = (v: number | null) => (v == null ? "—" : `${formatNumber(v, { maximumFractionDigits: 1 })} m²`);
export const formatPerM2 = (v: number | null) => (v == null ? null : `${currency(v)} / m²`);
export const formatRooms = (v: number | null) =>
  v == null ? "—" : v === 1 ? t("1 pokój", "1 room") : t(v < 5 ? `${v} pokoje` : `${v} pokoi`, `${v} rooms`);
export const formatFloor = (v: number | null) => (v == null ? "—" : v === 0 ? t("parter", "ground floor") : t(`${v}. piętro`, `floor ${v}`));
export const formatMarket = (v: string | null) =>
  v === "primary" ? t("rynek pierwotny", "new build") : v === "secondary" ? t("rynek wtórny", "resale") : "—";
export const formatDate = (v: string | null) =>
  v == null ? "—" : new Date(v).toLocaleDateString(intlLocale.value, { day: "numeric", month: "long", year: "numeric" });
export const formatCondition = (v: Features["condition"]) => v == null ? null : {
  toRenovate: t("do remontu", "needs renovation"),
  good: t("dobry", "good"),
  renovated: t("po remoncie", "renovated"),
  new: t("nowe / deweloperskie", "new / developer finish"),
}[v];
export const formatFact = (v: boolean | null) => (v == null ? t("brak informacji", "not specified") : v ? t("tak", "yes") : t("nie", "no"));

export interface Me {
  id: number;
  email: string | null;
  isGuest: boolean;
}

export interface Recommendation {
  listing: ListingSummary;
  score: number;
  similarTo: number;
  reasons: string[];
}

export const startSession = () => request<Me>("POST", "/session");
export const getFavorites = () => get<ListingSummary[]>("/me/favorites");
export const getRecommendations = (signal?: AbortSignal) => get<Recommendation[]>("/me/recommendations", undefined, signal);
export const addFavorite = (id: number) => request<void>("PUT", `/me/favorites/${id}`);
export const removeFavorite = (id: number) => request<void>("DELETE", `/me/favorites/${id}`);
export const register = (email: string, password: string) => request<Me>("POST", "/auth/register", { body: { email, password } });
export const login = (email: string, password: string) => request<Me>("POST", "/auth/login", { body: { email, password } });
export const logout = () => request<void>("POST", "/auth/logout");

export interface ManualListingInput {
  title: string;
  authorName: string;
  city: string;
  district: string;
  description: string;
  pricePln: number;
  areaM2: number;
  rooms: number | null;
  floor: number | null;
  market: ListingSummary["market"];
}

export interface OwnListing {
  id: number;
  title: string;
}

export const getOwnListings = (signal?: AbortSignal) => get<OwnListing[]>("/me/listings", undefined, signal);
export const publishListing = (body: ManualListingInput) => request<{ id: number }>("POST", "/me/listings", { body });
export const updateOwnListing = (id: number, body: ManualListingInput) => request<void>("PUT", `/me/listings/${id}`, { body });
export const deleteOwnListing = (id: number) => request<void>("DELETE", `/me/listings/${id}`);
