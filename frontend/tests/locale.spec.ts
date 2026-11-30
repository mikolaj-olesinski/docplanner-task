import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

test("language switches in place and is remembered across pages and reloads", async ({ page }) => {
  await mockApi(page);
  await page.goto("/?city=Krak%C3%B3w&minArea=40");
  await expect(page.locator("html")).toHaveAttribute("lang", "pl");
  await expect(page.getByRole("link", { name: "Moje oferty" })).toBeVisible();

  await page.getByRole("button", { name: "English" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  expect(new URL(page.url()).searchParams.get("minArea")).toBe("40");
  const filters = page.getByRole("button", { name: /^Filters/ });
  if (await filters.isVisible()) await filters.click();
  await expect(page.getByRole("button", { name: "Apply", exact: true })).toBeVisible();
  await expect(page.getByLabel("Minimum area")).toHaveValue("40");
  await expect(page.getByRole("heading", { name: "Mieszkanie testowe 1", exact: true })).toBeVisible();

  await page.getByRole("link", { name: "My listings" }).click();
  await expect(page.getByRole("heading", { name: "My listings" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "My listings" })).toBeVisible();
  await page.getByRole("button", { name: "Polski" }).click();
  await expect(page.getByRole("heading", { name: "Moje oferty" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "pl");
});

test("the English assistant shows a localized session error and preserves the sent text", async ({ page }) => {
  await mockApi(page);
  await page.route("**/api/chat", (route) =>
    route.fulfill({ status: 401, json: { detail: "Sesja wygasła. Odśwież stronę." } }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("button", { name: "AI assistant" }).click();
  await page.getByLabel("Message").fill("Show my favorites");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const log = page.getByRole("log");
  await expect(log).toContainText("Show my favorites");
  await expect(log).toContainText("Your session has expired.");
});
