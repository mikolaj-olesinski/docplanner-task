import { expect, test, type Page } from "@playwright/test";
import { mockApi } from "./fixtures";

const sse = (events: [string, unknown][]) => events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");
const offer = { id: 3, title: "Mieszkanie testowe 3", district: "Podgórze", price_pln: 503000, area_m2: 43, rooms: 2, url: "/oferty/3" };

async function mockChat(page: Page, answers: string[]) {
  const requests: Record<string, unknown>[] = [];
  await page.route("**/api/chat", (route) => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ contentType: "text/event-stream", body: answers.shift() ?? "" });
  });
  return requests;
}

test("czat odpowiada strumieniem, linkuje tylko zweryfikowane oferty i pokazuje karty", async ({ page }) => {
  await mockApi(page);
  const requests = await mockChat(page, [
    sse([
      ["token", { text: "Już szukam." }],
      ["reset", {}],
      ["tool", { name: "search_listings" }],
      ["token", { text: "Polecam **Podgórze**: [#3] oraz [#99]." }],
      ["citations", { listings: [offer], unverified: [99] }],
      ["done", {}],
    ]),
  ]);
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("radio", { name: "Rozmowa" }).click();
  await page.getByLabel("Wiadomość").fill("Co polecasz?");
  await page.getByRole("button", { name: "Wyślij" }).click();

  const reply = page.locator(".msg.assistant");
  await expect(reply).toContainText("Polecam Podgórze: #3 oraz .");
  await expect(reply).not.toContainText("Już szukam");
  await expect(reply.locator("strong").first()).toHaveText("Podgórze");
  await expect(reply.getByRole("link", { name: "#3", exact: true })).toHaveAttribute("href", "/oferty/3");
  await expect(reply.locator(".cards a")).toHaveCount(1); // #99 was never returned by a tool: no link, no card
  expect(requests[0]).toMatchObject({ message: "Co polecasz?", mode: "chat" });
  expect(String(requests[0].threadId).length).toBeGreaterThanOrEqual(8);
});

test("doradca pokazuje przyciski odpowiedzi i trzyma osobną rozmowę od trybu rozmowy", async ({ page }) => {
  await mockApi(page);
  const requests = await mockChat(page, [
    sse([["suggestions", { options: ["do 600 tys.", "pomiń"] }], ["token", { text: "Jaki masz budżet?" }], ["citations", { listings: [], unverified: [] }], ["done", {}]]),
    sse([["token", { text: "Ile pokoi?" }], ["citations", { listings: [], unverified: [] }], ["done", {}]]),
    sse([["token", { text: "Cześć." }], ["citations", { listings: [], unverified: [] }], ["done", {}]]),
  ]);
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("button", { name: "Zacznij dobieranie mieszkania" }).click();
  await expect(page.locator(".msg.assistant")).toHaveText("Jaki masz budżet?");
  await page.getByRole("button", { name: "do 600 tys." }).click();
  await expect(page.locator(".msg.assistant").last()).toHaveText("Ile pokoi?");

  await page.getByRole("radio", { name: "Rozmowa" }).click();
  await expect(page.locator(".msg")).toHaveCount(0);
  await page.getByLabel("Wiadomość").fill("hej");
  await page.getByRole("button", { name: "Wyślij" }).click();
  await expect(page.locator(".msg.assistant")).toHaveText("Cześć.");

  expect(requests.map((r) => r.mode)).toEqual(["advisor", "advisor", "chat"]);
  expect(requests[0].threadId).toBe(requests[1].threadId);
  expect(requests[2].threadId).not.toBe(requests[0].threadId);
});

test("błąd serwisu jest pokazany w rozmowie", async ({ page }) => {
  await mockApi(page);
  await page.route("**/api/chat", (route) => route.fulfill({ status: 429, json: { detail: "Za dużo wiadomości. Poczekaj chwilę." } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByLabel("Wiadomość").fill("hej");
  await page.getByRole("button", { name: "Wyślij" }).click();
  await expect(page.locator(".msg.failed")).toContainText("Za dużo wiadomości");
});
