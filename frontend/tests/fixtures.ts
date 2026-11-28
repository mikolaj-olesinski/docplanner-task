import type { Page } from "@playwright/test";

const make = (id: number, over: Record<string, unknown> = {}) => ({
  id,
  title: `Mieszkanie testowe ${id}`,
  city: "Kraków",
  district: "Podgórze",
  pricePln: 500000 + id * 1000,
  pricePerM2Pln: 15000,
  areaM2: 40 + id,
  rooms: 2,
  floor: 1,
  market: "secondary",
  publishedAt: "2026-11-27T10:00:00+00:00",
  mainPhoto: null,
  ...over,
});

export const detail = (id: number, photos: number) => ({
  ...make(id),
  description: "Pierwszy akapit opisu.\n\nDrugi akapit z balkonem.",
  // Offer 3 was processed by the LLM worker; the others were not.
  descriptionMarkdown: id === 3 ? "**Pierwszy** akapit opisu.\n\n- Balkon od południa\n- Garaż w cenie" : null,
  features: id === 3
    ? { balcony: true, parking: true, elevator: null, monthlyFeePln: 650, condition: "good", highlights: [{ label: "Ogrzewanie", value: "miejskie" }] }
    : null,
  // Offer 2 has no coordinates.
  latitude: id === 2 ? null : 50.0614,
  longitude: id === 2 ? null : 19.9372,
  advertiserType: "private",
  source: "olx",
  sourceUrl: "https://www.olx.pl/d/oferta/test",
  photos: Array.from({ length: photos }, (_, i) => ({ url: `/fake/photo-${id}-${i}.svg`, sourceUrl: null })),
  mainPhoto: photos ? { url: `/fake/photo-${id}-0.svg`, sourceUrl: null } : null,
});

export interface Seen { listings: URLSearchParams[]; map: URLSearchParams[] }

/** Serves 45 offers (page size 20 -> 3 pages) and records every list request. */
export async function mockApi(page: Page): Promise<Seen> {
  const seen: Seen = { listings: [], map: [] };
  const svg = (color: string) => `<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="${color}"/></svg>`;

  await page.route("**/fake/*.svg", (route) =>
    route.fulfill({ contentType: "image/svg+xml", body: svg(route.request().url().endsWith("-0.svg") ? "#3d7f89" : "#c58a3c") }),
  );
  // 1x1 transparent PNG instead of OpenStreetMap tiles, so the tests need no network.
  await page.route("https://tile.openstreetmap.org/**", (route) =>
    route.fulfill({ contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64") }),
  );
  await page.route(/\/api\/listings\/map(\?.*)?$/, (route) => {
    seen.map.push(new URL(route.request().url()).searchParams);
    return route.fulfill({
      json: [1, 2, 3].map((id) => ({ id, title: `Mieszkanie testowe ${id}`, latitude: 50.05 + id / 100, longitude: 19.93 + id / 100, pricePln: 500000 + id * 1000, areaM2: 40 + id, rooms: 2 })),
    });
  });
  await page.route("**/api/listings/filters", (route) =>
    route.fulfill({
      json: {
        cities: ["Kraków"],
        districts: [{ city: "Kraków", district: "Podgórze" }, { city: "Kraków", district: "Krowodrza" }],
        pricePln: { min: 189000, max: 3600000 },
        areaM2: { min: 15, max: 120 },
        rooms: { min: 1, max: 5 },
      },
    }),
  );
  await page.route(/\/api\/listings\/\d+$/, (route) => {
    const id = Number(route.request().url().split("/").pop());
    if (id === 404) return route.fulfill({ status: 404, json: { title: "Not found", status: 404 } });
    return route.fulfill({ json: detail(id, id === 2 ? 0 : 3) });
  });
  await page.route(/\/api\/listings(\?.*)?$/, (route) => {
    const params = new URL(route.request().url()).searchParams;
    seen.listings.push(params);
    const current = Number(params.get("page") ?? 1);
    if (params.get("q") === "nic") {
      return route.fulfill({ json: { items: [], page: 1, pageSize: 20, totalItems: 0, totalPages: 0 } });
    }
    const first = (current - 1) * 20;
    const count = Math.max(0, Math.min(20, 45 - first));
    const items = Array.from({ length: count }, (_, i) => make(first + i + 1, { mainPhoto: i === 0 ? { url: "/fake/photo-main.svg", sourceUrl: null } : null }));
    return route.fulfill({ json: { items, page: current, pageSize: 20, totalItems: 45, totalPages: 3 } });
  });
  return seen;
}
