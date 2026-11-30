import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

test("serce zapisuje i usuwa ulubione, a licznik w nagłówku to pokazuje", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  const heart = page.getByRole("button", { name: "Dodaj do ulubionych: Mieszkanie testowe 1", exact: true });
  await expect(heart).toHaveAttribute("aria-pressed", "false");
  await heart.click();

  await expect(page.getByRole("button", { name: "Usuń z ulubionych: Mieszkanie testowe 1" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("link", { name: /^Ulubione/ })).toContainText("1");
  await expect.poll(() => seen.account.calls).toEqual(["PUT favorite 1"]);
  expect(page.url()).toMatch(/\/$/); // the click on the heart did not open the offer

  await page.reload(); // the heart comes back from the server, not from memory
  await expect(page.getByRole("button", { name: "Usuń z ulubionych: Mieszkanie testowe 1" })).toBeVisible();
  await page.getByRole("button", { name: "Usuń z ulubionych: Mieszkanie testowe 1" }).click();
  await expect(page.getByRole("link", { name: /^Ulubione/ })).not.toContainText("1");
  await expect.poll(() => seen.account.favorites).toEqual([]);
});

test("strona ulubionych pokazuje zapisane oferty i polecane z powodami, a usunięcie serca chowa kartę", async ({ page }) => {
  const seen = await mockApi(page);
  seen.account.favorites = [3, 4];
  await page.goto("/ulubione");

  await expect(page.locator(".grid").first().locator(".card")).toHaveCount(2);
  await expect(page.getByRole("heading", { name: "Polecane dla Ciebie" })).toBeVisible();
  await expect(page.getByRole("list", { name: /Dlaczego polecamy/ })).toContainText("ta sama dzielnica (Podgórze)");

  await page.getByRole("button", { name: "Usuń z ulubionych: Mieszkanie testowe 3" }).click();
  await expect(page.locator(".grid").first().locator(".card")).toHaveCount(1);
});

test("zapisane oferty są widoczne mimo opóźnienia i błędu polecanych ofert", async ({ page }) => {
  const seen = await mockApi(page);
  seen.account.favorites = [3];
  let reply!: () => void;
  const pending = new Promise<void>((resolve) => { reply = resolve; });
  await page.route("**/api/me/recommendations", async (route) => {
    await pending;
    await route.fulfill({ status: 503 });
  });
  const requested = page.waitForRequest("**/api/me/recommendations");
  const saved = page.getByRole("heading", { name: "Mieszkanie testowe 3", exact: true });
  try {
    await page.goto("/ulubione");
    await requested;
    await expect(saved).toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: "Ładowanie polecanych ofert…" })).toBeVisible();
  } finally {
    reply();
  }
  await expect(page.getByText("Nie udało się pobrać polecanych ofert.")).toBeVisible();
  await expect(saved).toBeVisible();
});

test("pusta strona ulubionych podpowiada, co zrobić", async ({ page }) => {
  await mockApi(page);
  await page.goto("/ulubione");
  await expect(page.getByText("Nie masz jeszcze ulubionych ofert")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Polecane dla Ciebie" })).toHaveCount(0);
});

test("serce na stronie oferty", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/oferty/3");
  await page.getByRole("button", { name: "Dodaj do ulubionych: Mieszkanie testowe 3" }).click();
  await expect(page.getByRole("button", { name: "Usuń z ulubionych: Mieszkanie testowe 3" })).toContainText("W ulubionych");
  await expect.poll(() => seen.account.favorites).toEqual([3]);
});

test("gość zakłada konto, a błędy rejestracji i logowania są po polsku", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  await expect(page.getByText("Gość")).toBeVisible();
  await page.getByRole("button", { name: "Zaloguj się" }).click();

  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("E-mail").fill("zajety@example.test");
  await dialog.getByLabel("Hasło").fill("dlugiehaslo");
  await dialog.getByRole("button", { name: "Załóż konto", exact: true }).click();
  await expect(dialog.getByRole("alert")).toContainText("już istnieje");

  await dialog.getByRole("radio", { name: "Mam konto" }).click();
  await dialog.getByLabel("Hasło").fill("zle-haslo");
  await dialog.getByRole("button", { name: "Zaloguj się" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Nieprawidłowy e-mail lub hasło");

  await dialog.getByRole("radio", { name: "Nowe konto" }).click();
  await dialog.getByLabel("E-mail").fill("ala@example.test");
  await dialog.getByRole("button", { name: "Załóż konto", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("ala@example.test")).toBeVisible();
  expect(seen.account.calls).toContain("register ala@example.test");

  await page.getByRole("button", { name: "Wyloguj" }).click();
  await expect(page.getByText("Gość")).toBeVisible();
  expect(seen.account.calls.at(-1)).toBe("logout ");
});

test("informacja o ciasteczku znika po zamknięciu i nie wraca po przeładowaniu", async ({ page }) => {
  await mockApi(page, { cookieNotice: true });
  await page.goto("/");
  const notice = page.getByRole("region", { name: "Informacja o ciasteczkach" });
  await expect(notice).toContainText("jednego ciasteczka sesji");
  await notice.getByRole("button", { name: "Rozumiem" }).click();
  await expect(notice).toBeHidden();
  await page.reload();
  await expect(page.getByRole("button", { name: "Asystent AI" })).toBeVisible();
  await expect(notice).toBeHidden();
});
