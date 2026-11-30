import { expect, test } from "@playwright/test";
import { detail, mockApi } from "./fixtures";

test("właściciel publikuje ofertę, pokazuje jej autora, edytuje ją i usuwa", async ({ page }) => {
  const seen = await mockApi(page);
  seen.account.email = "konto@example.test";
  let offer: { id: number; title: string; authorName: string } | null = null;
  await page.route("**/api/me/listings", async (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: offer ? [offer] : [] });
    offer = { id: 70, ...route.request().postDataJSON() };
    await route.fulfill({ status: 201, json: { id: 70 } });
  });
  await page.route("**/api/me/listings/70", async (route) => {
    offer = route.request().method() === "DELETE" ? null : { id: 70, ...route.request().postDataJSON() };
    await route.fulfill({ status: 204 });
  });
  await page.route("**/api/listings/70", (route) =>
    route.fulfill({ json: { ...detail(70, 0), ...offer, source: "manual", sourceUrl: null, latitude: null, longitude: null } }),
  );

  await page.goto("/");
  await page.getByRole("link", { name: "Moje oferty" }).click({ timeout: 3500 });
  await page.getByRole("button", { name: "Dodaj ofertę" }).click();
  await page.getByLabel("Tytuł").fill("Mieszkanie koło parku");
  await page.getByLabel("Nazwa autora").fill("Anna z Krakowa");
  await page.getByLabel("Miasto").fill("Kraków");
  await page.getByLabel("Cena (zł)").fill("550000");
  await page.getByLabel("Powierzchnia (m²)").fill("45.5");
  await page.getByRole("button", { name: "Opublikuj" }).click();
  await page.getByRole("link", { name: "Mieszkanie koło parku" }).click();
  await expect(page.getByText("Dodano przez: Anna z Krakowa")).toBeVisible();
  await expect(page.getByRole("link", { name: /Zobacz ofertę w/ })).toHaveCount(0);
  await page.getByRole("button", { name: /Dodaj do ulubionych/ }).click();
  await expect(page.getByRole("link", { name: /^Ulubione/ })).toContainText("1");

  await page.getByRole("link", { name: "Moje oferty" }).click();
  await page.getByRole("button", { name: /Edytuj ofertę/ }).click();
  await expect(page.getByLabel("Tytuł")).toHaveValue("Mieszkanie koło parku");
  await page.getByLabel("Tytuł").fill("Mieszkanie obok parku");
  await page.getByRole("button", { name: "Zapisz zmiany" }).click();
  await expect(page.getByRole("link", { name: "Mieszkanie obok parku" })).toBeVisible();
  await page.getByRole("button", { name: /Usuń ofertę/ }).click();
  await page.getByRole("button", { name: "Potwierdź usunięcie" }).click();
  await expect(page.getByText("Nie masz jeszcze własnych ofert.")).toBeVisible();
  await expect(page.getByRole("link", { name: /^Ulubione/ })).toHaveText("Ulubione", { timeout: 1500 });
});

test("gość widzi informację o logowaniu zamiast formularza publikacji", async ({ page }) => {
  await mockApi(page);
  await page.goto("/moje-oferty");
  await expect(page.getByText("Zaloguj się lub załóż konto, aby publikować oferty.")).toBeVisible({ timeout: 3500 });
  await expect(page.getByRole("button", { name: "Dodaj ofertę" })).toHaveCount(0);
});
