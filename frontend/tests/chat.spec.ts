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

test("czat odpowiada strumieniem i pokazuje po jednym linku do zweryfikowanych ofert", async ({ page }) => {
  await mockApi(page);
  const requests = await mockChat(page, [
    sse([
      ["token", { text: "Już szukam." }],
      ["reset", {}],
      ["tool", { name: "search_listings" }],
      ["token", { text: "Polecam **Podgórze**: [#3]( /oferty/3 ) oraz [#99](/oferty/99)." }],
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
  await expect(reply.getByRole("link")).toHaveCount(1); // #99 was never returned by a tool.
  expect(requests[0]).toMatchObject({ message: "Co polecasz?", mode: "chat" });
  expect(String(requests[0].threadId).length).toBeGreaterThanOrEqual(8);
});

test("czat pokazuje tabelę ofert, listę numerowaną i wypunktowaną z bloków", async ({ page }) => {
  await mockApi(page);
  await mockChat(page, [
    sse([
      ["tool", { name: "render" }],
      [
        "blocks",
        {
          blocks: [
            { type: "text", markdown: "Najtańsze oferty:" },
            { type: "offers", columns: ["price", "area", "price_m2"], rows: [{ ...offer, price_m2: 11698 }] },
            { type: "numbered", items: ["Pierwsza [#3]", "Druga **ważna**"] },
            { type: "bullets", items: ["balkon", "winda [#99]"] },
            { type: "table", columns: ["Cecha", "Wartość"], rows: [["Piętro", "2"]] },
          ],
        },
      ],
      ["suggestions", { options: ["Zawęź"] }],
      ["citations", { listings: [offer], unverified: [99] }],
      ["done", {}],
    ]),
  ]);
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("radio", { name: "Rozmowa" }).click();
  await page.getByLabel("Wiadomość").fill("Pokaż oferty");
  await page.getByRole("button", { name: "Wyślij" }).click();

  const reply = page.locator(".msg.assistant");
  await expect(reply).toContainText("Najtańsze oferty:");
  const offers = reply.locator("table").first();
  await expect(offers.locator("th")).toHaveText(["Oferta", "Cena", "Metraż", "zł/m²"]);
  await expect(offers.getByRole("link", { name: "#3" })).toHaveAttribute("href", "/oferty/3");
  await expect(offers.locator("tbody td").nth(1)).toContainText("503");
  await expect(reply.locator("ol li")).toHaveText(["Pierwsza #3", "Druga ważna"]);
  await expect(reply.locator("ul li")).toHaveText(["balkon", "winda"]); // #99 was never returned by a tool
  await expect(reply.locator("table").nth(1).locator("td")).toHaveText(["Piętro", "2"]);
  await expect(page.getByRole("log").getByRole("button", { name: "Zawęź" })).toBeVisible();
});

test("lista numerowana zapisana jako tekst jest rozbita na osobne punkty", async ({ page }) => {
  await mockApi(page);
  await mockChat(page, [sse([["token", { text: "Oferty:\n1. Pierwsza\n2. Druga" }], ["citations", { listings: [], unverified: [] }], ["done", {}]])]);
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("radio", { name: "Rozmowa" }).click();
  await page.getByLabel("Wiadomość").fill("hej");
  await page.getByRole("button", { name: "Wyślij" }).click();
  await expect(page.locator(".msg.assistant li")).toHaveText(["Pierwsza", "Druga"]);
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
  await page.getByRole("log").getByRole("button", { name: "do 600 tys." }).click();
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

const saved = {
  threadId: "11111111-aaaa-bbbb-cccc-222222222222",
  mode: "chat",
  title: "Co polecasz?",
  updatedAt: "2026-11-28 12:00:00.000",
  messages: [
    { role: "user", text: "Co polecasz?", cited: [] },
    { role: "assistant", text: "Polecam [#3].", cited: [offer] },
  ],
  suggestions: ["Pokaż podobne"],
};

test("po odświeżeniu czat przywraca ostatnią rozmowę i kontynuuje ją w tym samym wątku", async ({ page }) => {
  await mockApi(page);
  const { messages: _messages, suggestions: _suggestions, ...info } = saved;
  await page.route("**/api/chat/threads", (route) => route.fulfill({ json: [info] }));
  await page.route(`**/api/chat/threads/${saved.threadId}`, (route) => route.fulfill({ json: saved }));
  const requests = await mockChat(page, [sse([["token", { text: "Jasne." }], ["citations", { listings: [], unverified: [] }], ["done", {}]])]);

  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("radio", { name: "Rozmowa" }).click();
  await expect(page.locator(".msg.user")).toHaveText("Co polecasz?");
  await expect(page.locator(".msg.assistant").getByRole("link", { name: "#3", exact: true })).toHaveAttribute("href", "/oferty/3");
  await page.getByRole("button", { name: "Pokaż podobne" }).click();
  await expect(page.locator(".msg.assistant").last()).toHaveText("Jasne.");
  expect(requests[0]).toMatchObject({ threadId: saved.threadId, message: "Pokaż podobne" });
});

test("historia pozwala otworzyć i usunąć rozmowę", async ({ page }) => {
  await mockApi(page);
  const { messages: _messages, suggestions: _suggestions, ...info } = saved;
  const longTitle = `${saved.title} ${"Chcę porównać mieszkania w różnych dzielnicach Krakowa. ".repeat(3)}`;
  let threads = [{ ...info, title: longTitle }];
  const deleted: string[] = [];
  await page.route("**/api/chat/threads", (route) => route.fulfill({ json: threads }));
  await page.route(`**/api/chat/threads/${saved.threadId}`, (route) => {
    if (route.request().method() === "DELETE") {
      deleted.push(saved.threadId);
      threads = [];
      return route.fulfill({ status: 204 });
    }
    return route.fulfill({ json: saved });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("button", { name: "Historia" }).click();
  await expect(page.getByRole("list", { name: "Poprzednie rozmowy" })).toContainText("Co polecasz?");
  const remove = page.getByRole("button", { name: "Usuń rozmowę: " + longTitle });
  await expect(remove).toBeInViewport({ ratio: 1, timeout: 2000 });
  await remove.click();
  expect(deleted).toEqual([saved.threadId]);
  await expect(page.getByRole("button", { name: "Historia" })).toBeDisabled();
});

test("brak sesji w czacie daje czytelny komunikat", async ({ page }) => {
  await mockApi(page);
  await page.route("**/api/chat", (route) => route.fulfill({ status: 401, json: { detail: "Sesja wygasła. Odśwież stronę." } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByLabel("Wiadomość").fill("hej");
  await page.getByRole("button", { name: "Wyślij" }).click();
  await expect(page.locator(".msg.failed")).toContainText("Sesja wygasła");
});

test("ucięty strumień odpowiedzi pokazuje błąd zamiast połowy odpowiedzi", async ({ page }) => {
  await mockApi(page);
  await mockChat(page, [sse([["token", { text: "Połowa odpo" }]])]);
  await page.goto("/");
  await page.getByRole("button", { name: "Asystent AI" }).click();
  await page.getByRole("textbox").fill("Cześć");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/Połączenie przerwane/)).toBeVisible();
});

test.describe("ulubione w czacie", () => {
  test("zaznaczone ulubione trafiają do czatu jako kontekst i można je usunąć", async ({ page }) => {
    const seen = await mockApi(page);
    seen.account.favorites = [1, 2, 3];
    const requests = await mockChat(page, [sse([["token", { text: "Porównane." }], ["citations", { listings: [], unverified: [] }], ["done", {}]])]);
    await page.goto("/ulubione");
    await page.getByLabel("Zaznacz do czatu: Mieszkanie testowe 1").check();
    await page.getByLabel("Zaznacz do czatu: Mieszkanie testowe 2").check();
    await page.getByRole("button", { name: "Dodaj do czatu" }).click();

    const chips = page.getByRole("list", { name: "Oferty dodane do rozmowy" });
    await expect(chips.getByRole("listitem").filter({ hasText: "Mieszkanie testowe 1" })).toBeVisible();
    await expect(chips).toContainText("Mieszkanie testowe 2");
    await chips.getByRole("button", { name: /Usuń z rozmowy: Mieszkanie testowe 2/ }).click();
    await expect(chips).not.toContainText("Mieszkanie testowe 2");

    await page.getByLabel("Wiadomość").fill("Który jest tańszy?");
    await page.getByRole("button", { name: "Wyślij" }).click();
    await expect(page.locator(".msg.assistant")).toContainText("Porównane.");
    expect(requests[0]).toMatchObject({ mode: "chat", context: [1] });
  });

  test("przeciągnięcie karty na czat dodaje ofertę", async ({ page }, info) => {
    test.skip(info.project.name === "mobile", "Przeciąganie to skrót dla myszy; na telefonie służą pola wyboru.");
    const seen = await mockApi(page);
    seen.account.favorites = [1, 2];
    await page.goto("/ulubione");
    await page.getByRole("button", { name: "Asystent AI" }).click();
    await page.locator(".pickable", { hasText: "Mieszkanie testowe 2" }).locator("a.card").dragTo(page.getByLabel("Wiadomość"));
    await expect(page.getByRole("list", { name: "Oferty dodane do rozmowy" })).toContainText("Mieszkanie testowe 2");
  });

  test("czat przyjmuje najwyżej pięć ofert naraz", async ({ page }) => {
    const seen = await mockApi(page);
    seen.account.favorites = [1, 2, 3, 4, 5, 6];
    await page.goto("/ulubione");
    for (let i = 1; i <= 6; i++) await page.getByLabel(`Zaznacz do czatu: Mieszkanie testowe ${i}`).check();
    await page.getByRole("button", { name: "Dodaj do czatu" }).click();
    await expect(page.getByRole("list", { name: "Oferty dodane do rozmowy" }).getByRole("listitem")).toHaveCount(6); // 5 offers + the hint
    await expect(page.getByRole("alert")).toContainText("maksymalnie 5");
  });
});
