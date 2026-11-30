import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

test("widok mapy pokazuje pinezkę dla każdej oferty z lokalizacją", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Mapa" }).click();
  await expect(page).toHaveURL(/view=map/);
  await expect(page.getByRole("status").filter({ hasText: "3 ofert na mapie" })).toBeVisible();
  await expect(page.locator(".leaflet-marker-icon")).toHaveCount(3);
  await expect(page.locator(".card")).toHaveCount(0);
  expect(seen.map.at(-1)?.get("page")).toBeNull();
});

test("mapa korzysta z tych samych filtrów co lista", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/?view=map&district=Podg%C3%B3rze&minPrice=400000&sort=priceAsc&page=2");
  await expect(page.locator(".leaflet-marker-icon")).toHaveCount(3);
  expect(Object.fromEntries(seen.map.at(-1)!)).toEqual({ district: "Podgórze", minPrice: "400000" });
  expect(seen.listings).toHaveLength(0);
});

test("klik w pinezkę otwiera okno z linkiem do oferty", async ({ page }) => {
  await mockApi(page);
  await page.goto("/?view=map");
  await page.locator(".leaflet-marker-icon").first().click();
  const popup = page.locator(".leaflet-popup");
  await expect(popup.getByRole("heading")).toHaveText("Mieszkanie testowe 1");
  await expect(popup.getByText("501 000 zł", { exact: true })).toBeVisible();
  await expect(popup.getByText("41 m² · 2 pokoje", { exact: true })).toBeVisible();
  await popup.getByRole("link", { name: "Zobacz ofertę" }).click();
  await expect(page).toHaveURL(/\/oferty\/\d+$/);
});

test("nearby pins stay accessible and show their full labels after zooming in", async ({ page }) => {
  await mockApi(page);
  await page.route("**/api/listings/map", (route) => route.fulfill({
    json: [
      { id: 1, title: "Mieszkanie z ceną", latitude: 50.06, longitude: 19.9, pricePln: 501000, areaM2: 41, rooms: 2 },
      { id: 2, title: "Mieszkanie bez ceny", latitude: 50.06, longitude: 19.903, pricePln: null, areaM2: null, rooms: null },
    ],
  }));
  await page.goto("/?view=map");
  await expect(page.locator(".pin-price")).toHaveCount(1);
  const dot = page.getByRole("button", { name: /Mieszkanie bez ceny/ });
  await expect(dot).toHaveClass(/pin-dot/);
  await dot.press("Enter");
  const popup = page.locator(".leaflet-popup");
  await expect(popup.getByRole("heading")).toHaveText("Mieszkanie bez ceny");
  await expect(popup.getByText("Cena na zapytanie")).toBeVisible();
  await expect(popup.locator(".map-popup-unit")).toHaveCount(0);
  await expect(popup.locator(".map-popup-facts")).toHaveCount(0);
  await popup.getByRole("button", { name: "Zamknij okno mapy" }).click();

  await page.getByRole("button", { name: "Powiększ" }).click();
  await expect(page.locator(".pin-price")).toHaveCount(2);
});

test("powrót na listę zachowuje filtry", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/?view=map&q=balkon");
  await page.getByRole("button", { name: "Lista" }).click();
  await expect(page).not.toHaveURL(/view=/);
  await expect(page.locator(".card").first()).toBeVisible();
  expect(seen.listings.at(-1)?.get("q")).toBe("balkon");
});

test("strona oferty pokazuje mapkę, a oferta bez współrzędnych jej nie ma", async ({ page }) => {
  await mockApi(page);
  await page.goto("/oferty/1");
  await expect(page.getByRole("heading", { name: "Lokalizacja" })).toBeVisible();
  await expect(page.locator(".map.single .leaflet-marker-icon")).toHaveCount(1);
  await page.goto("/oferty/2");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Lokalizacja" })).toHaveCount(0);
});

test("leaving the map during zoom does not report a browser error", async ({ page }) => {
  await mockApi(page);
  const errors: Error[] = [];
  page.on("pageerror", (error) => errors.push(error));
  await page.goto("/?view=map");

  await page.locator(".leaflet-control-zoom-in").evaluate(async (zoom) => {
    (zoom as HTMLAnchorElement).click();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
  await page.getByRole("button", { name: "Lista" }).click();
  await expect(page.locator(".card").first()).toBeVisible();
  // Leaflet's zoom transition fallback runs 250 ms after starting a zoom.
  await page.waitForTimeout(300);
  expect(errors).toEqual([]);
});

test("map pins show the asking price and price per square metre in the selected currency format", async ({ page }) => {
  await mockApi(page);
  await page.goto("/?view=map");
  const pin = page.locator(".pin").filter({ hasText: "501 000" });
  await expect(pin.getByText("501 000 zł", { exact: true })).toBeVisible({ timeout: 2500 });
  await expect(pin.getByText("12 220 zł / m²", { exact: true })).toBeVisible();
  await pin.click();
  const popup = page.locator(".leaflet-popup");
  await expect(popup.getByRole("link", { name: "Zobacz ofertę" })).toBeVisible();

  await page.getByRole("button", { name: "English" }).click();
  const englishPin = page.locator(".pin").filter({ hasText: "PLN 501,000" });
  await expect(englishPin.getByText("PLN 12,220 / m²", { exact: true })).toBeVisible();
  await expect(popup.getByText("PLN 12,220 / m²", { exact: true })).toBeVisible();
  await expect(popup.getByRole("link", { name: "View listing" })).toBeVisible();
});
