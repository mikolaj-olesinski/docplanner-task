import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

test("karta prowadzi do szczegółów, galeria przełącza zdjęcia", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await page.locator(".card").first().click();
  await expect(page).toHaveURL(/\/oferty\/1$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Mieszkanie testowe 1");
  await expect(page.getByText("Drugi akapit z balkonem.")).toBeVisible();

  const counter = page.locator(".counter");
  await expect(counter).toHaveText("1 / 3");
  await page.getByRole("button", { name: "Następne zdjęcie" }).click();
  await expect(counter).toHaveText("2 / 3");
  await page.getByRole("button", { name: "Zdjęcie 3" }).click();
  await expect(counter).toHaveText("3 / 3");
  await page.getByRole("button", { name: "Następne zdjęcie" }).click();
  await expect(counter).toHaveText("1 / 3");
  await page.locator(".gallery").focus();
  await page.keyboard.press("ArrowLeft");
  await expect(counter).toHaveText("3 / 3");
});

test("link do oryginału otwiera portal w nowej karcie", async ({ page }) => {
  await mockApi(page);
  await page.goto("/oferty/1");
  const link = page.getByRole("link", { name: "Zobacz ofertę w OLX" });
  await expect(link).toHaveAttribute("href", "https://www.olx.pl/d/oferta/test");
  await expect(link).toHaveAttribute("target", "_blank");
});

test("oferta bez zdjęć pokazuje zastępnik zamiast galerii", async ({ page }) => {
  await mockApi(page);
  await page.goto("/oferty/2");
  await expect(page.getByRole("img", { name: /Brak zdjęcia/ })).toBeVisible();
  await expect(page.locator(".thumbs")).toHaveCount(0);
  await expect(page.locator(".nav")).toHaveCount(0);
});

test("nieistniejąca oferta pokazuje komunikat 404", async ({ page }) => {
  await mockApi(page);
  await page.goto("/oferty/404");
  await expect(page.getByRole("alert")).toContainText("Nie znaleziono tej oferty.");
});
