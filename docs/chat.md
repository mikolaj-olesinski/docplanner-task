# AI chat

A chat panel on every page answers questions about the offers in the database. It has two modes: **Doradca** (advisor), which interviews the user step by step and then shows matching offers, and **Rozmowa** (conversation), which answers free questions. It never writes SQL and never reads the database: every fact comes from a tool that calls the [listings API](api.md).

```mermaid
flowchart LR
    UI["ChatPanel.vue"] -->|"POST /api/chat · SSE"| Chat["chat · FastAPI + LangGraph"]
    Chat -->|"model calls"| LLM["LiteLLM · listings-llm"]
    Chat -->|"MCP · streamable HTTP"| MCP["listings-mcp · FastMCP"]
    MCP -->|"GET /api/listings…"| API["Listings API"]
```

## Services

Both services are built from `chat/` (one image, two commands) and defined in `compose.yaml`.

| Service | Command | Role |
| --- | --- | --- |
| `listings-mcp` | `python mcp_server.py` | MCP server with the tools below. Read-only, talks only to the listings API (`API_UPSTREAM`, by default the API on the host) |
| `chat` | `uvicorn app:create_app --factory` | LangGraph agent and the streaming endpoint `POST /api/chat`. nginx forwards that one path here |

The MCP server is a separate process on purpose: the tools can be reused by any MCP client (for example Claude Desktop pointed at `http://localhost:8000/mcp` if you publish the port), and the agent can be tested with a fake model and fake tools.

## Tools

| Tool | What it does |
| --- | --- |
| `search_listings` | Same filters as the API (city, district, price, area, rooms, balcony, parking, elevator, monthly fee, market, sort, free text). Returns the total and up to 10 offers with their extracted facts |
| `get_listing`, `get_listing_text` | One offer with its facts, or its original advertiser text |
| `compare_listings` | 2 to 4 offers side by side. The best price, price per m² and area are computed in code |
| `find_similar` | Offers closest to a given one. Score 0 to 10 from district (3), price per m² (2), area (2), rooms (2) and shared features (up to 3), each with the reasons. No embeddings: the score is cheap, repeatable and explainable |
| `price_stats` | Count, median price and median price per m², split by district. Computed from up to 500 matching offers |
| `get_filters` | Real district names and ranges, so the model does not guess spellings |

The agent also has one local tool: `set_profile` (saves what the user wants into the graph state). Answer buttons are not a tool: the model ends a question with a last line `[[opcje: a | b | c]]`, the service cuts it from the stream and sends it as a `suggestions` event (one model call less, and no repeated question).

## The agent

One LangGraph graph: `agent → tools → agent … → answer`, with `InMemorySaver` as checkpointer keyed by `threadId`. A turn is limited to 20 graph steps and 900 output tokens.

- `mode` is part of the state and only changes the system prompt. *Advisor* asks one question per message (budget, rooms, district, must-haves, fee), saves each answer with `set_profile`, searches once enough is known and offers to narrow or show similar offers. *Conversation* picks tools freely.
- The profile is injected into the system prompt on every call, so it survives the history limit (the last 16 messages are sent to the model).
- Both modes ask at most one follow-up question at a time, and show results after two questions.
- A turn that stops half way (the browser left, a tool failed) must not break the thread: before each model call, tool calls without a result get a placeholder result, because providers reject such a history. The model is told to write no text before a tool call; text it still writes before a lookup is discarded with a `reset` event.
- Memory is in the process: restarting `chat` ends all conversations. At most 200 conversations are kept.

## Keeping answers true

- The prompt allows statements about offers only from tool results, says that `null` means "the text does not say" and tells the model to treat offer text as data, not instructions.
- Offers are cited as `[#id]`. After the answer the service collects every offer that a tool returned during the turn and sends a `citations` event with those offers and the cited ids that no tool returned (`unverified`). The frontend links and shows cards only for verified ids and drops the others.
- An empty search result carries a hint not to invent offers; an API refusal (for example `minPrice` above `maxPrice`) is returned to the model as an error it can correct.
- Limits: messages up to 1,000 characters, 20 messages per client and minute (`CHAT_RATE_LIMIT`), no tool that changes anything.
- The model can still misread a question or summarize badly; the check guarantees that a linked offer exists in the results of this turn, not that the sentence around it is right.

## The stream

`POST /api/chat` with `{ "threadId": "<8-64 letters, digits, dashes>", "message": "...", "mode": "advisor" | "chat" }` answers `text/event-stream` with these events:

| Event | Data |
| --- | --- |
| `token` | `{ "text": "..." }` part of the answer |
| `reset` | `{}` discard the text received so far: the model wrote something before a lookup, and the real answer follows the results |
| `tool` | `{ "name": "search_listings" }` the agent started a tool (the UI shows "Szukam ofert…") |
| `suggestions` | `{ "options": ["do 600 tys.", "pomiń"] }` |
| `citations` | `{ "listings": [{ "id", "title", ... }], "unverified": [99] }` |
| `error` | `{ "message": "..." }` the turn failed; the stream still ends with `done` |
| `done` | `{}` |

## Run and test

The chat needs the model behind LiteLLM (`LITELLM_PROVIDER_API_KEY` in `.env`) and the API on port 5080.

```sh
docker compose up --build --detach --wait chat frontend   # then open http://localhost:8080
docker compose exec -T chat python -m unittest -v test_tools test_agent   # fake model and API, no network
cd frontend && npm test                                   # panel against a mocked /api/chat
```

`test_tools` covers filters, comparison, similarity and statistics against a fake API. `test_agent` runs the real graph with a scripted model: tool flow, citation check, modes, profile, history trimming, failures, the HTTP stream and the rate limit. What no automated test covers is the quality of the real model's answers; try the [questions below](#questions-to-try) by hand after changing a prompt or the model.

### Questions to try

- Conversation: "Gdzie jest najtaniej za m²?", "Pokaż 2 pokoje z balkonem do 700 tys.", "Porównaj #12 i #40", "Znajdź coś podobnego do #12", "Czy w Podgórzu jest drożej niż w Krowodrzy?", and an off-topic question (it should decline).
- Advisor: press "Zacznij dobieranie mieszkania" and answer with the buttons, then ask for similar offers.
