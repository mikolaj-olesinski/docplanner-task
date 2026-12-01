# Listings API

The API serves imported and user-published offers from MySQL. The contract is the OpenAPI document in [`openapi.json`](openapi.json), also served at `/openapi/v1.json`. A test fails when the running API and that file differ, so a contract change is always a reviewed change.

## Run it

The [default Compose stack](../README.md#run-the-demo) exposes the API at `http://localhost:5080` and connects it to MySQL on the Compose network. To run the API directly during development, set the connection string to a MySQL instance that is reachable from the host.

```sh
ConnectionStrings__Listings="Server=127.0.0.1;Port=3306;User ID=listings_worker;Password=...;Database=listings" \
  dotnet run --project src/Docplanner.Listings.Api -- --urls http://localhost:5080
```

[`listings.http`](../src/Docplanner.Listings.Api/listings.http) has a request for every endpoint. `/health` checks process liveness. Query `/api/listings?pageSize=1` to verify database access.

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/listings` | One page of offers: full-text search, filters, sorting, paging |
| `GET /api/listings/{id}` | One offer with description and photos; `404` problem details when it does not exist |
| `GET /api/listings/map` | A point (id, title, coordinates, price, area, rooms) for every offer with coordinates that matches the same filters as the list; sort and paging are ignored; at most 1000 points |
| `GET /api/listings/filters` | Cities, districts, price/area/room ranges, and `hasAmenityFilters` for the filter form |
| `POST /api/session` | Starts or resumes the browser's session; creates an anonymous guest and sets the cookie when there is none |
| `POST /api/auth/register` | Turns the guest into an account (e-mail and password); favorites stay |
| `POST /api/auth/login` | Logs in; favorites of the guest session in use join the account's |
| `POST /api/auth/logout` | Ends the session |
| `GET /api/me` | The current user (`{ id, email, isGuest }`); `401` without a valid session |
| `GET /api/me/favorites`, `PUT` / `DELETE /api/me/favorites/{listingId}` | The user's favorite offers (newest first, at most 500); add and remove are idempotent |
| `GET /api/me/listings`, `POST /api/me/listings` | List the account's own offers or publish a new one |
| `PUT /api/me/listings/{id}`, `DELETE /api/me/listings/{id}` | Edit or remove one of the account's own offers |
| `GET /api/me/recommendations` | Up to 8 offers similar to the favorites, each with `score`, `similarTo` and `reasons` |

### Query parameters of `GET /api/listings`

All are optional.

| Parameter | Meaning |
| --- | --- |
| `q` | Words to find in title or description. Every word must appear. Case and accents are ignored (`garaz` finds `garaż`). A word matches as a part of a longer word (`mieszkani` finds `mieszkanie`). Words need two or more letters or digits. |
| `city`, `district` | Exact name; case and accents ignored |
| `minPrice`, `maxPrice` | Price in PLN, inclusive |
| `minArea`, `maxArea` | Area in m², inclusive |
| `minRooms`, `maxRooms` | Number of rooms, inclusive |
| `market` | `primary` or `secondary` |
| `balcony`, `parking`, `elevator` | `true` keeps offers whose description states it; `false` keeps offers whose description says it is absent. Offers that were not processed by the LLM worker or whose text is silent are excluded either way |
| `maxFee` | Highest monthly building fee in PLN; offers without a stated fee are excluded |
| `sort` | `relevance` (default with `q`), `newest` (default without `q`), `priceAsc`, `priceDesc`, `pricePerM2Asc`, `areaDesc` |
| `page`, `pageSize` | Page from 1; 1 to 100 offers per page, default 20 |

`hasAmenityFilters` indicates that the catalog has at least one successfully extracted amenity or known monthly fee. The frontend uses it to show whether the amenity controls have data available.

A filter excludes offers whose value is unknown: `minPrice=1` hides offers without a price. When sorting by price, price per m² or area, offers without that value come last. Ties are ordered by id, so pages never overlap.

The response is `{ items, page, pageSize, totalItems, totalPages }`. Invalid values (`minPrice` above `maxPrice`, `pageSize=500`, an unknown `sort`, `q` without a usable word) return `400` with problem details naming the parameter.

## Accounts and favorites

Identity is an `httpOnly` cookie, `listings_session`, set by the API. The frontend calls `POST /api/session` once when it starts; every visitor then has a user, first an anonymous **guest** (no e-mail) and after `register` an account on the same row, so what the guest saved stays. Other services, such as the chat, send the visitor's cookie to `GET /api/me` to learn who is asking.

- **Cookie and session.** The cookie holds 32 random bytes (base64url). Only its SHA-256 is stored (`sessions.token_hash`), so a copy of the database cannot be replayed as a login. It is `HttpOnly`, `SameSite=Lax` (no cross-site POST, PUT or DELETE carries it, which is the CSRF defence), `Secure` when the request is HTTPS, valid 90 days. Register and login issue a new token and delete the old one, so a token seen while the user was a guest stops working. Expired sessions and abandoned guests are deleted by a background job (see [Concurrency](concurrency.md)).
- **Passwords.** PBKDF2-HMAC-SHA256 from the .NET base library, 600,000 iterations, 16-byte salt, stored as `pbkdf2-sha256$iterations$salt$hash`, compared in constant time. A wrong e-mail takes as long as a wrong password and gets the same `401`. E-mails are stored lowercase and unique. Passwords are 8 to 128 characters.
- **Login from a guest session.** The guest's favorites are copied to the account and the empty guest user is deleted. Chat conversations of that guest are not moved (they live in the chat service and stay with the guest).
- **Recommendations.** Every other offer is scored against each of the 20 newest favorites and keeps its best score: same district 3, price per m² up to 2 (30 % tolerance), area up to 2 (40 %), same rooms 2 (one apart 1), shared balcony, parking and elevator 1 each. Maximum 12. A missing value scores nothing. These are the weights of the chat's `find_similar` tool, written again in C# in `Recommender.cs`; the reasons are Polish sentences for the UI.
- **Limits.** `POST /api/session` and `/api/auth/*` answer `429` with `Retry-After` when one address calls them too often (nginx passes the visitor's address in `X-Forwarded-For`). Five wrong passwords in a row lock that account for five minutes (also `429`). Details and the reasoning are in [Concurrency](concurrency.md).
- **Not done yet.** No e-mail verification and no password reset.

The three tables (`users`, `sessions`, `favorites`) are in `infra/mysql/01-schema.sql`; the log-in lock columns are added by `infra/mysql/04-login-throttle.sql`. A database created before them needs the `CREATE TABLE` statements at the end of that file run once; the MySQL init script runs only on an empty data directory.

## User-published offers

Publishing and managing offers requires a registered account. The session cookie identifies the owner. The API returns `401` without a valid session, `403` for a guest, and `404` when an offer does not belong to the caller. A successful publish returns `201` with the ID and a `Location` header. Edits and removals return `204`.

Required fields are title, public author name, city, price in PLN and floor area in m². District, description, number of rooms, floor and market are optional. The public list and detail include `authorName`. The account e-mail and owner ID are private. A user-published offer has `source: "manual"` and `sourceUrl: null`. It is searchable alongside imported offers, with the usual placeholders for missing photos or coordinates. The background AI enrichment job processes only imported offers.

See the [database upgrade](infrastructure.md#upgrade-an-existing-database-for-user-published-offers) for an existing MySQL volume.

## Extracted fields

`GET /api/listings/{id}` adds `descriptionMarkdown` (the same description with headings in bold and enumerations as `-` bullets) and `features` (`balcony`, `parking`, `elevator`, `monthlyFeePln`, `condition`, `highlights`). Both are `null` until the [enrichment worker](infrastructure.md#llm-enrichment) has processed the offer. A fact inside `features` is `null` when the description does not state it.

## Contract rules for the frontend

- JSON properties are camelCase and enums are camelCase strings. Missing values are `null`, never `0` or an empty string.
- Prices are PLN numbers, areas are m², times are ISO 8601 in UTC.
- An offer is identified by its numeric `id`. `sourceUrl` links to the original portal offer when there is one. `source` identifies the portal or a manual publication.
- Photos: every offer has `mainPhoto` (`null` when it has none) and the detail response has `photos` in display order. A photo is `{ url, sourceUrl }`. The frontend always shows `url`: for a stored file it is a path on this API (`/api/photos/<stored-relative-path>`, so prefix the API address), otherwise the portal CDN address, which is also `sourceUrl`. Compose mounts the importer's `photos-data` volume read-only at `/data/photos`. A standalone API can use `Photos__Directory` to read files from a different location. If the database points to a local file that is absent, the photo endpoint returns 404.

## Search notes

Search uses MySQL's ngram full-text index in boolean mode: each word becomes a required phrase, so every word must be present. The ngram parser has no stemmer; matching a word as a fragment is how Polish inflection (`mieszkanie`, `mieszkania`, `mieszkań`) is covered. The cost is that very short fragments match more than expected. The index depends on `innodb-ft-enable-stopword=OFF`; see the [infrastructure guide](infrastructure.md#data-model).

## Not covered yet

- Registering an e-mail that already has an account answers `409` with a clear message, so a visitor can learn whether an address is registered. This is a deliberate trade-off for the demo, where a clear error matters more; the per-address rate limit slows enumeration. A production system would send a confirmation e-mail and answer the same way in both cases.
- The API uses the importer's MySQL account. Separate accounts with grants for each service's reads and writes would narrow access.
