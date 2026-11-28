# Frontend

A Vue 3, Vue Router, Vite, and TypeScript app in `frontend/`. It has two pages and no state library.

## Pages

| Route | View | Content |
| --- | --- | --- |
| `/` | `views/ListView.vue` | Search box, filters (city, district, price, area, rooms, market), sorting, paging, and a card per offer |
| `/oferty/:id` | `views/DetailView.vue` | Photo gallery, price, area, rooms, floor, location, the full description, and a link to the original offer |

- The state of the list page lives in the URL query (`q`, `city`, `minPrice`, `sort`, `page`, and so on), the same names as the [API parameters](api.md#query-parameters-of-get-apilistings). A search can be shared or reloaded as is, and the back button restores it.
- `src/api.ts` holds the response types and the fetch helpers. It is the only place that knows the API paths.
- Missing values are shown as a dash. An offer without photos shows a placeholder (`components/PhotoFrame.vue`).
- `components/ChatPanel.vue` is the [AI chat](chat.md) panel, shown on every page. `src/chat.ts` reads the event stream of `POST /api/chat`. Two modes keep separate conversations; only offers confirmed by the service become links.
- Photo URLs from the API are used as given. Stored photos are paths on the API, so they go through the same `/api` proxy as the data.

## Run

```sh
cd frontend
npm ci
npm run dev        # http://localhost:5173, proxies /api to http://localhost:5080 (API_URL) and /api/chat to http://localhost:8000 (CHAT_URL)
npm run build      # type check and production build
```

The API must be reachable on port 5080; see the [API guide](api.md#run-it). With Compose, `docker compose up --build --detach --wait frontend` serves the built app with nginx at http://localhost:8080 and forwards `/api` to `API_UPSTREAM`.

## Tests

```sh
npm test           # Playwright against a mocked API (tests/fixtures.ts)
```

Run `npx playwright install chromium` once first. The tests cover search, filters, sorting, paging, URL state, the detail page, and the no-photo case. `npm run screenshots` regenerates the images in [`screenshots/`](screenshots) from the same mocked data.
