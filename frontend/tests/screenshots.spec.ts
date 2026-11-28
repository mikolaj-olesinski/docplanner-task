import { test } from "@playwright/test";
import { mockApi } from "./fixtures";

// Run with `npm run screenshots`. The shots use synthetic offers, never scraped content.
test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to refresh docs/screenshots");

test("zrzuty ekranu", async ({ page }, info) => {
  await mockApi(page);
  const shot = (name: string, fullPage = false) =>
    page.screenshot({ path: `../docs/screenshots/${name}-${info.project.name}.png`, fullPage });
  await page.goto("/");
  await page.locator(".card img").first().waitFor();
  await shot("list");
  await page.locator(".card").first().click();
  await page.locator(".thumbs").waitFor();
  await page.getByRole("button", { name: "Następne zdjęcie" }).click();
  await shot("detail", true);
  await page.goto("/");
  await page.getByRole("button", { name: /Dodaj do ulubionych: Mieszkanie testowe 1$/ }).click();
  await page.getByRole("link", { name: /^Ulubione/ }).click();
  await page.getByRole("heading", { name: "Polecane dla Ciebie" }).waitFor();
  await shot("favorites", true);
});
