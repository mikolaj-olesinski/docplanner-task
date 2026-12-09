# Frontend

A Vue 3, Vue Router, Vite, and TypeScript app in `frontend/`. It uses shared reactive state for accounts and favorites.

## How it is put together

```mermaid
flowchart TD
    Main["main.ts: router"] --> App["App.vue: header, current page, chat panel, cookie notice"]
    App --> Views["views/: List, Detail, Favorites, OwnListings"]
    App --> Chat["components/ChatPanel.vue"]
    Views --> Comp["components/: ListingCard, ListingsMap, PhotoFrame, FavoriteButton"]
    Views --> Api["api.ts: types and fetch"]
    Views --> State["account.ts: user and favorites<br/>attach.ts: offers added to the chat<br/>locale.ts: PL or EN"]
    Chat --> ChatTs["chat.ts: event stream"]
    Chat --> State
    Api -->|"/api"| Nginx["nginx or the Vite proxy"]
    ChatTs -->|"/api/chat"| Nginx
```

The path of one search:

```mermaid
sequenceDiagram
    participant U as User
    participant V as ListView
    participant R as Router (URL)
    participant A as api.ts
    participant S as nginx and API

    U->>V: fills filters, presses Apply
    V->>R: router.push with the query
    R-->>V: query changed
    V->>V: abort the previous request
    V->>A: getListings(params)
    A->>S: GET /api/listings?...
    S-->>A: one page of offers
    A-->>V: typed result
    V-->>U: cards and pager
```

The form never calls the API directly. It writes the URL, and the URL change loads the data, so reload, back button, and a shared link behave the same way.

## Why it is built this way

| Decision | Reason | What it costs |
| --- | --- | --- |
| A single-page Vue app served as static files | No second server to run, and nginx can cache the hashed assets | No server rendering, so search engines see an almost empty page |
| URL as the state of the search | Shareable, survives reload, one source of truth | Every value is a string and must be parsed |
| Small shared modules with `ref`, no Pinia | Only the user, favorites, attached offers, and language are shared | Module singletons are harder to test alone and would get messy if the state grew |
| One origin: nginx forwards `/api` | No CORS setup, and the session cookie just works | The frontend and API deploy behind the same proxy |
| `fetch` in one file, no HTTP library | Paths, errors, and types live in one place | No caching or automatic retry |
| Descriptions rendered as Vue nodes, never `v-html` | Advertiser text cannot inject markup or scripts | Only paragraphs, bullets, and bold are supported |
| Leaflet loaded only when a map is shown | The first page stays small | A short wait on the first map |

## Where readability and architecture fall short

- `ListView.vue` holds the form, URL handling, loading, pagination, and markup. A `useListingSearch` composable plus `FilterPanel` and `Pager` components would split it.
- `ChatPanel.vue` (about 300 lines) mixes conversation state, history, drag and drop, and the stream handling. The state belongs in its own module.
- Types in `api.ts` are written by hand. They could be generated from `docs/openapi.json`, so the two cannot drift.
- Translations are pairs written inline, `t("pl", "en")`. A third language would need message files.
- `FavoritesView.vue` translates the API's Polish recommendation reasons with regular expressions. The API should return codes.

## Pages

| Route | View | Content |
| --- | --- | --- |
| `/` | `views/ListView.vue` | Search box, filters (city, district, price, area, rooms, market), sorting, paging, and a card per offer |
| `/ulubione` | `views/FavoritesView.vue` | Saved offers, recommendations, and adding offers to the chat |
| `/moje-oferty` | `views/OwnListingsView.vue` | Signed-in users publish, edit and remove their offers |
| `/oferty/:id` | `views/DetailView.vue` | Photo gallery, price, area, rooms, floor, location, the full description, and a link to the original offer |

- The state of the list page lives in the URL query (`q`, `city`, `minPrice`, `sort`, `page`, and so on), the same names as the [API parameters](api.md#query-parameters-of-get-apilistings). A search can be shared or reloaded as is, and the back button restores it.
- The list has two views, **Lista** and **Mapa** (`view=map` in the URL). The map (`components/ListingsMap.vue`, Leaflet with OpenStreetMap tiles, no API key) shows a marker for every offer matching the current filters, not only the current page: it calls `GET /api/listings/map` with the same filters and ignores `page` and `sort`. Price labels show the asking price and the calculated price per square metre when the area is known. When labels would overlap, some offers become small dots and can show a price label after zooming in. Clicking either marker opens the offer summary and its detail link. Offers without coordinates have no pin, so the map count can be lower than the list count. Leaflet is loaded only when a map is shown.
- The offer page shows a small map of the offer's location when the API returned coordinates. Portals publish approximate positions, and the page says so.
- `src/api.ts` holds the response types and the fetch helpers. It is the only place that knows the API paths.
- Missing values are shown as a dash. An offer without photos shows a placeholder (`components/PhotoFrame.vue`).
- `account.ts` holds who the browser is and its favorites (shared state, optimistic hearts). `App.vue` starts the session once (`POST /api/session`); the server sets the cookie. `components/AccountMenu.vue` and `AuthDialog.vue` show the guest or the e-mail, login, registration and logout; `FavoriteButton.vue` is the heart on cards and on the offer page; `views/FavoritesView.vue` (`/ulubione`) lists the favorites and the recommendations with their reasons; `CookieNotice.vue` explains the one session cookie (dismissal is remembered in `localStorage`; the cookie itself is essential, so there is nothing to refuse).
- **Moje oferty** uses the existing account session. A public author name appears on the cards and details of user-published offers.
- `components/ChatPanel.vue` is the [AI chat](chat.md) panel, shown on every page. It restores the latest conversation of each mode on open and has a history list. `src/chat.ts` reads the event stream of `POST /api/chat`. Two modes keep separate conversations; only offers confirmed by the service become links.
- Photo URLs from the API are used as given. Stored photos are paths on the API, so they go through the same `/api` proxy as the data.

## Interface language

The header offers **PL** and **EN**. Polish is the default. The choice is stored in the browser and updates the current page without changing its URL, filters or draft. `src/locale.ts` owns the language choice and locale-aware formatting. Amounts are in PLN in both languages. Imported and user-written listing content keeps its original wording, and the assistant replies in the language of the conversation.

## Run

```sh
cd frontend
npm ci
npm run dev        # http://localhost:5173, proxies /api to http://localhost:5080 (API_URL) and /api/chat to http://localhost:8000 (CHAT_URL)
npm run build      # type check and production build
```

The [default Compose stack](../README.md#run-the-demo) exposes the built app on port 8080 and the API on port 5080. The local Vite server uses that API. Set `API_UPSTREAM` for nginx or `API_URL` for Vite when using a different API address.

## Tests

```sh
npm test           # Playwright against a mocked API (tests/fixtures.ts)
```

Run `npx playwright install chromium` once first. The tests cover search, filters, sorting, paging, URL state, the map view and its filters, the detail page (with and without a map), and the no-photo case. The tests replace the OpenStreetMap tiles with a blank image, so they need no network. `npm run screenshots` regenerates the images in [`screenshots/`](screenshots) from the same mocked data.

The suite also covers favorites, log-in, publishing, the chat panel, and the language switch, on a desktop and a phone viewport.

### Tests I would add next

| Missing | Why it matters | How |
| --- | --- | --- |
| A check that the mocks match the real contract | A mocked test can pass while the API has changed | Generate types from `docs/openapi.json` and type the fixtures with them |
| Unit tests for `parseMarkdown`, `parseEvent`, `splitCitations`, and the reason translation | Pure functions with edge cases, now covered only through the browser | Add Vitest and test them directly |
| One browser test against the real stack | Nothing clicks through UI, API, and database together | A small Playwright smoke test in the Compose CI job: search, open an offer, save it |
| Automated accessibility checks | Labels and roles are written by hand | `@axe-core/playwright` on the main pages |
