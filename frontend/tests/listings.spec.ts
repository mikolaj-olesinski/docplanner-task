import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

test("lista pokazuje oferty, liczbę wyników i zastępuje brakujące zdjęcia", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("status").filter({ hasText: "45 ofert" })).toBeVisible();
  await expect(page.locator(".card")).toHaveCount(20);
  await expect(page.locator(".card img").first()).toBeVisible();
  await expect(page.getByRole("img", { name: /Brak zdjęcia/ }).first()).toBeVisible();
});

test("wyszukiwanie wysyła zapytanie i zapisuje je w adresie URL", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  await page.getByRole("searchbox").fill("balkon");
  await page.getByRole("button", { name: "Szukaj" }).click();
  await expect(page).toHaveURL(/q=balkon/);
  await expect.poll(() => seen.listings.at(-1)?.get("q")).toBe("balkon");
});

test("filtry i sortowanie trafiają do API", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  if (await page.getByRole("button", { name: /Filtry/ }).isVisible()) await page.getByRole("button", { name: /Filtry/ }).click();
  const filters = page.getByRole("form", { name: "Filtry" });
  await filters.getByLabel("Dzielnica").selectOption("Podgórze");
  await filters.getByLabel("Cena od").fill("400000");
  await filters.getByLabel("Cena do").fill("900000");
  await filters.getByLabel("Pokoje od").fill("2");
  await filters.getByRole("button", { name: "Zastosuj" }).click();
  await page.getByLabel("Sortuj").selectOption("priceAsc");
  await expect.poll(() => Object.fromEntries(seen.listings.at(-1) ?? [])).toMatchObject({
    district: "Podgórze", minPrice: "400000", maxPrice: "900000", minRooms: "2", sort: "priceAsc",
  });
});

test("filtry metrażu przyjmują wartości dziesiętne", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  if (await page.getByRole("button", { name: /Filtry/ }).isVisible()) await page.getByRole("button", { name: /Filtry/ }).click();
  const filters = page.getByRole("form", { name: "Filtry" });
  await filters.getByLabel("Powierzchnia od").fill("49.25");
  await filters.getByLabel("Powierzchnia do").fill("52.75");
  await filters.getByRole("button", { name: "Zastosuj" }).click();

  await expect(page).toHaveURL(/minArea=49\.25&maxArea=52\.75/);
  await expect.poll(() => Object.fromEntries(seen.listings.at(-1) ?? [])).toMatchObject({
    minArea: "49.25", maxArea: "52.75",
  });
});

test("paginacja przechodzi między stronami", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  const pager = page.getByRole("navigation", { name: "Strony wyników" });
  await expect(pager.getByRole("button", { name: "Poprzednia" })).toBeDisabled();
  await pager.getByRole("button", { name: "3", exact: true }).click();
  await expect(page).toHaveURL(/page=3/);
  await expect(page.locator(".card")).toHaveCount(5);
  await expect(pager.getByRole("button", { name: "Następna" })).toBeDisabled();
  expect(seen.listings.at(-1)?.get("page")).toBe("3");
});

test("pusty wynik pozwala wyczyścić filtry", async ({ page }) => {
  await mockApi(page);
  await page.goto("/?q=nic");
  await expect(page.getByText("Brak ofert dla tych kryteriów.")).toBeVisible();
  await page.getByRole("button", { name: "Wyczyść filtry" }).click();
  await expect(page.locator(".card").first()).toBeVisible();
});

test("błąd API pokazuje komunikat", async ({ page }) => {
  await mockApi(page);
  await page.route("**/api/listings/filters", (r) => r.fulfill({ json: {} }));
  await page.route(/\/api\/listings(\?.*)?$/, (r) => r.fulfill({ status: 400, json: { detail: "minPrice is above maxPrice." } }));
  await page.goto("/?minPrice=9&maxPrice=1");
  await expect(page.getByRole("alert")).toContainText("minPrice is above maxPrice.");
});

test("filtry udogodnień trafiają do API tylko po zaznaczeniu", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  if (await page.getByRole("button", { name: /Filtry/ }).isVisible()) await page.getByRole("button", { name: /Filtry/ }).click();
  const filters = page.getByRole("form", { name: "Filtry" });
  await filters.getByLabel("Balkon lub taras").check();
  await filters.getByLabel("Czynsz do (zł)").fill("700");
  await filters.getByRole("button", { name: "Zastosuj" }).click();
  await expect.poll(() => Object.fromEntries(seen.listings.at(-1) ?? [])).toMatchObject({ balcony: "true", maxFee: "700" });
  expect(seen.listings.at(-1)?.has("parking")).toBe(false);
});

test("filtry udogodnień są niedostępne bez odczytanych danych", async ({ page }) => {
  await mockApi(page, { hasAmenityFilters: false });
  await page.goto("/");
  if (await page.getByRole("button", { name: /Filtry/ }).isVisible()) await page.getByRole("button", { name: /Filtry/ }).click();
  const filters = page.getByRole("form", { name: "Filtry" });
  await expect(filters.getByLabel("Balkon lub taras")).toBeDisabled();
  await expect(filters.getByLabel("Czynsz do (zł)")).toBeDisabled();
  await expect(filters.getByText("Brak odczytanych danych o udogodnieniach i czynszu.")).toBeVisible();
  await expect(filters.getByLabel("Powierzchnia od")).toBeEnabled();

  await page.goto("/?balcony=true");
  if (await page.getByRole("button", { name: /Filtry/ }).isVisible()) await page.getByRole("button", { name: /Filtry/ }).click();
  await filters.getByLabel("Balkon lub taras").uncheck();
  await filters.getByRole("button", { name: "Zastosuj" }).click();
  await expect(page).toHaveURL("/");
  await expect(filters.getByLabel("Balkon lub taras")).toBeDisabled();
});

test("na wąskim ekranie (320 px) strona nie przewija się w poziomie", async ({ page }) => {
  await mockApi(page);
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto("/");
  await expect(page.locator(".card")).toHaveCount(20);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.locator(".card").first().click();
  await expect(page).toHaveURL(/\/oferty\/\d+/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const detailOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(detailOverflow).toBeLessThanOrEqual(0);
});
