# Next steps

What is planned after the current prototype. Items 1, 3 and 6 are partly done (see below); the rest is not implemented. The LLM items depend on the [LiteLLM gateway](infrastructure.md#ai-gateway-litellm), which is already running.

## 1. More facts extracted from descriptions with an LLM

**Done in part:** `worker/enrich.py` extracts balcony, parking, elevator, monthly fee, condition, and key-feature rows, with filters in the API and UI (see [LLM enrichment](infrastructure.md#llm-enrichment)). Still open: storage room, heating, year of construction, furnished, pets, a prompt version column, and the hand-labelled check below.

The structured fields cover price, area, rooms, floor, and market. The description holds more: balcony, garage or parking space, elevator, storage room, heating, year of construction, condition, furnished or not, pets allowed.

- A job reads each description and returns a fixed JSON object with these facts. Each fact is true, false, or unknown, so unknown never turns into false.
- The result goes into a separate table (or JSON column) with the model name and the prompt version, so a better model or prompt can re-run the extraction without losing the earlier result.
- The facts become API filters and filter controls in the UI.
- Check: compare the extracted values with a hand-labelled sample of about 30 offers before relying on them.

## 2. Better extraction

Fixes for known problems in the source data:

- Resolve conflicts between the title and the structured fields (for example 48.89 m² in the title and 44.47 m² in the area field) and keep both values visible.
- Normalize the district and street names that the portals write in different ways.
- Detect duplicate offers beyond the `cross_listing_ref` that the portals provide.

## 3. Cleaner descriptions

**Done in part:** the same worker marks headings and bullet lines, and the program renders the description as Markdown with unchanged wording, and the offer page shows it. The short summary is not implemented.

Advertiser text is often in capitals, repeats the title, or contains boilerplate. An LLM step would produce a short summary and a cleaned description for display. The original text stays in the database and remains the input for extraction and search.

## 4. Search by keywords and natural language

Free-text search (`q`) exists. No keyword or tag feature exists yet. Two additions:

- Tags per offer, taken from the extracted facts (`garage`, `balcony`, `elevator`), shown on cards and used as filters.
- A query box that turns a sentence such as "two rooms near the center with a balcony under 700k" into API filters through the gateway. The API keeps validating the filters, so the model cannot send anything the endpoint does not accept.

## 5. Map

Done: the list has a map view with a price pin per offer that matches the filters, fed by `GET /api/listings/map`, and the offer page has a small location map. See the [frontend guide](frontend.md). Left out on purpose: a bounding-box filter and pin clustering, which only pay off with thousands of offers (the API caps the map at 1000 points). Still to measure: how many offers lack coordinates; they stay in the list but have no pin.

## Accounts and favorites

**Done:** guest sessions, accounts, favorites, recommendations and persistent chat memory (see [API](api.md#accounts-and-favorites) and [AI chat](chat.md#sessions-and-memory)). Open: login rate limit, e-mail verification and password reset, merging a guest's chats on login, saved searches, removing abandoned guests.

## 6. AI chat

**Done in part:** see [AI chat](chat.md). Two modes (advisor and conversation), an MCP server with search, compare, similar offers and statistics, a LangGraph agent, streaming answers, and checked citations. Still open:

- Conversations are kept in the process memory only; a restart ends them. A MySQL checkpointer would keep them.
- The advisor profile covers budget, rooms, district, balcony, parking, elevator and fee, not floor, market or condition.
- Similar offers use a fixed score, not text embeddings.
- Token cost is not on a Grafana dashboard yet, and the rate limit is per process.
- There is no scripted evaluation of the real model's answers; the questions to try by hand are in the chat guide.

## Operations

- Run the API as a Compose service with a read-only database account and the photo volume mounted read-only.
- Schedule imports, for example one job per source per day.
- Track LLM cost and failures on a Grafana dashboard.
