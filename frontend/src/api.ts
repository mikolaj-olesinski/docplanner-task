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
  sourceUrl: string;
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
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function get<T>(path: string, params?: Record<string, string>, signal?: AbortSignal): Promise<T> {
  const query = params && Object.keys(params).length ? `?${new URLSearchParams(params)}` : "";
  const response = await fetch(`/api${path}${query}`, { signal });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, problem?.detail ?? problem?.title ?? "Nie udało się pobrać danych.");
  }
  return response.json();
}

export const getListings = (params: Record<string, string>, signal?: AbortSignal) =>
  get<Page>("/listings", params, signal);
export const getMap = (params: Record<string, string>, signal?: AbortSignal) =>
  get<MapPoint[]>("/listings/map", params, signal);
export const getListing = (id: string, signal?: AbortSignal) => get<ListingDetail>(`/listings/${id}`, undefined, signal);
export const getFilters = () => get<Filters>("/listings/filters");

// The contract says a photo is { url, sourceUrl }; a bare string is tolerated.
export const photoUrl = (photo: Photo | string | null | undefined) =>
  photo == null ? null : typeof photo === "string" ? photo : photo.url;

const pln = new Intl.NumberFormat("pl-PL", { style: "currency", currency: "PLN", maximumFractionDigits: 0 });
const num = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 1 });
export const formatPrice = (v: number | null) => (v == null ? "Cena na zapytanie" : pln.format(v));
export const formatArea = (v: number | null) => (v == null ? "—" : `${num.format(v)} m²`);
export const formatPerM2 = (v: number | null) => (v == null ? null : `${pln.format(v)} / m²`);
export const formatRooms = (v: number | null) =>
  v == null ? "—" : v === 1 ? "1 pokój" : v < 5 ? `${v} pokoje` : `${v} pokoi`;
export const formatFloor = (v: number | null) => (v == null ? "—" : v === 0 ? "parter" : `${v}. piętro`);
export const formatMarket = (v: string | null) =>
  v === "primary" ? "rynek pierwotny" : v === "secondary" ? "rynek wtórny" : "—";
export const formatDate = (v: string | null) =>
  v == null ? "—" : new Date(v).toLocaleDateString("pl-PL", { day: "numeric", month: "long", year: "numeric" });
export const formatCondition = (v: Features["condition"]) =>
  v == null ? null : { toRenovate: "do remontu", good: "dobry", renovated: "po remoncie", new: "nowe / deweloperskie" }[v];
export const formatFact = (v: boolean | null) => (v == null ? "brak informacji" : v ? "tak" : "nie");
