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
  await page.locator(".leaflet-popup").getByRole("link").click();
  await expect(page).toHaveURL(/\/oferty\/\d+$/);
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

  await page.getByRole("button", { name: "English" }).click();
  const englishPin = page.locator(".pin").filter({ hasText: "PLN 501,000" });
  await expect(englishPin.getByText("PLN 12,220 / m²", { exact: true })).toBeVisible();
  await englishPin.click();
  await expect(page.locator(".leaflet-popup").getByText("PLN 12,220 / m²", { exact: true })).toBeVisible();
});
