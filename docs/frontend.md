# Frontend

A Vue 3, Vue Router, Vite, and TypeScript app in `frontend/`. It uses shared reactive state for accounts and favorites.

## Pages

| Route | View | Content |
| --- | --- | --- |
| `/` | `views/ListView.vue` | Search box, filters (city, district, price, area, rooms, market), sorting, paging, and a card per offer |
| `/moje-oferty` | `views/OwnListingsView.vue` | Signed-in users publish, edit and remove their offers |
| `/oferty/:id` | `views/DetailView.vue` | Photo gallery, price, area, rooms, floor, location, the full description, and a link to the original offer |

- The state of the list page lives in the URL query (`q`, `city`, `minPrice`, `sort`, `page`, and so on), the same names as the [API parameters](api.md#query-parameters-of-get-apilistings). A search can be shared or reloaded as is, and the back button restores it.
- The list has two views, **Lista** and **Mapa** (`view=map` in the URL). The map (`components/ListingsMap.vue`, Leaflet with OpenStreetMap tiles, no API key) shows a marker for every offer matching the current filters, not only the current page: it calls `GET /api/listings/map` with the same filters and ignores `page` and `sort`. Price labels show the asking price and the calculated price per square metre when the area is known. When labels would overlap, some offers become small dots and can show a price label after zooming in. Clicking either marker opens the offer summary and its detail link. Offers without coordinates have no pin, so the map count can be lower than the list count. Leaflet is loaded only when a map is shown.
- The offer page shows a small map of the offer's location when the API returned coordinates. Portals publish approximate positions, and the page says so.
- `src/api.ts` holds the response types and the fetch helpers. It is the only place that knows the API paths.
- Missing values are shown as a dash. An offer without photos shows a placeholder (`components/PhotoFrame.vue`).
- `account.ts` holds who the browser is and its favorites (shared state, optimistic hearts). `App.vue` starts the session once (`POST /api/session`); the server sets the cookie. `components/AccountMenu.vue` and `AuthDialog.vue` show the guest or the e-mail, login, registration and logout; `FavoriteButton.vue` is the heart on cards and on the offer page; `views/FavoritesView.vue` (`/ulubione`) lists the favorites and the recommendations with their reasons; `CookieNotice.vue` explains the one session cookie (dismissal is remembered in `localStorage`; the cookie itself is essential, so there is nothing to refuse).
- **Moje oferty** uses the existing account session. A public author name appears on the cards and details of user-published offers.
- `components/ChatPanel.vue` is the [AI chat](chat.md) panel, shown on every page. It restores the latest conversation of each mode on open and has a history list. `src/chat.ts` reads the event stream of `POST /api/chat`. Two modes keep separate conversations; only offers confirmed by the service become links. `ChatBlocks.vue` renders the structured answer (text, bullet and numbered lists, tables, offer tables) as Vue nodes, never as HTML.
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
