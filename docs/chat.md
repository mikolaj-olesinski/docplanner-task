# AI chat

A chat panel on every page answers questions about the offers in the database. It has two modes: **Doradca** (advisor), which interviews the user step by step and then shows matching offers, and **Rozmowa** (conversation), which answers free questions. It never writes SQL and never reads the database: every fact comes from a tool that calls the [listings API](api.md).

```mermaid
flowchart LR
    UI["ChatPanel.vue"] -->|"/api/chat · SSE · session cookie"| Chat["chat · FastAPI + LangGraph"]
    Chat -->|"GET /api/me · favorites"| API
    Chat -->|"model calls"| LLM["LiteLLM · listings-llm"]
    Chat -->|"MCP · X-Session-Token header"| MCP["listings-mcp · FastMCP"]
    Chat --- DB[("MySQL database chat · conversations, checkpoints, counters")]
    MCP -->|"GET /api/listings…"| API["Listings API"]
```

## How one question is answered

The agent is a loop of two steps. The model cannot see any offer by itself: it asks for a tool, the program runs it, and the result goes back to the model.

```mermaid
flowchart TD
    S(["start"]) --> A["agent: call the model"]
    A -->|"the model asks for a tool"| T["tools: run it"]
    T -->|"result"| A
    A -->|"the model answers"| E(["end"])
```

Example, "show me 2 rooms up to 600,000": the model asks for `search_listings`, the tool calls `GET /api/listings`, the model reads the offers and answers with `[#id]` citations.

| File | Responsibility |
| --- | --- |
| `chat/app.py` | The HTTP endpoints: session check, limits, favorites, streaming the answer |
| `chat/agent.py` | The LangGraph graph, the system prompts, the citation check |
| `chat/mcp_server.py` | The list of tools the model may call (`@mcp.tool()`) |
| `chat/tools.py` | What each tool does with API data |
| `chat/api.py` | Read-only HTTP client for the listings API |
| `chat/identity.py` | Carries the session token to the tools |
| `chat/store.py` | Conversation list and rate limit counters |

How the tools know who is asking, without the model knowing:

```mermaid
sequenceDiagram
    participant B as Browser
    participant C as chat (app.py)
    participant M as listings-mcp
    participant A as Listings API

    B->>C: question + session cookie
    C->>A: GET /api/me with the cookie
    A-->>C: the user
    Note over C: the token is kept for this turn only, outside the prompt
    C->>M: tool call + X-Session-Token header
    M->>A: request with the cookie
    A-->>M: this user's data
    M-->>C: tool result
```

## Services

Both services are built from `chat/` (one image, two commands) and defined in the `ai` profile of `compose.yaml`.

| Service | Command | Role |
| --- | --- | --- |
| `listings-mcp` | `python mcp_server.py` | MCP server with the tools below. Read-only, talks only to the listings API (`API_UPSTREAM`, by default the Compose API service) |
| `chat` | `uvicorn app:create_app --factory` | LangGraph agent, the streaming endpoint `POST /api/chat` and the conversation endpoints. nginx forwards `/api/chat` and `/api/chat/*` here. Conversations live in the `chat` MySQL database |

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
| `get_my_favorites` | The offers the visitor saved, with their facts |
| `recommend_for_me` | Offers similar to the favorites, from `GET /api/me/recommendations`, with score and reasons |

`get_my_favorites` and `recommend_for_me` take no arguments. Who the visitor is never passes through the model: the chat service puts the session token into a context variable for the turn, the MCP client adds it to every request as the `X-Session-Token` header (`identity.py`), and the tool reads the header and calls the API with it as the session cookie. A tool call cannot ask for another user's data because there is no user parameter to fill in.

The agent also has one local tool: `set_profile` (saves what the user wants into the graph state). Answer buttons are not a tool: the model ends a question with a last line `[[opcje: a | b | c]]`, the service cuts it from the stream and sends it as a `suggestions` event (one model call less, and no repeated question).

## The agent

One LangGraph graph: `agent → tools → agent … → answer`, with a MySQL checkpointer (`langgraph-checkpoint-mysql`) keyed by user and `threadId`. A turn is limited to 20 graph steps and 900 output tokens.

- `mode` is part of the state and only changes the system prompt. *Advisor* asks one question per message (budget, rooms, district, must-haves, fee), saves each answer with `set_profile`, searches once enough is known and offers to narrow or show similar offers. *Conversation* picks tools freely.
- The profile is injected into the system prompt on every call, so it survives the history limit (the last 16 messages are sent to the model).
- Both modes ask at most one follow-up question at a time, and show results after two questions.
- A turn that stops half way (the browser left, a tool failed) must not break the thread: before each model call, tool calls without a result get a placeholder result, because providers reject such a history. The model is told to write no text before a tool call; text it still writes before a lookup is discarded with a `reset` event.
- The system prompt lists the visitor's favorites (up to 10, refreshed on every turn) and tells the model to use them as hints about taste, never as hard filters, and to call `get_my_favorites` or `recommend_for_me` when they are mentioned. Favorites may be cited without a tool call.

## Sessions and memory

- Every endpoint needs the session cookie. The chat service asks `GET /api/me` with it and answers `401` without a valid session; the rate limit counts per user (`CHAT_RATE_LIMIT`, default 20 messages a minute, counted in the shared database so it holds with any number of instances). Because a guest costs nothing to create, nginx also limits each visitor address to 30 chat requests a minute (burst 10, then `429`), and the service answers at most `CHAT_MAX_CONCURRENT_TURNS` (default 8) streams at once; more visitors get `429` "busy". The hard ceiling on cost is the LiteLLM budget (see [Spending limit](infrastructure.md#spending-limit)); when it is used up the chat says so.
- Conversations are stored in their own MySQL database, `chat` (`CHAT_DB_URL`, user `chat`, created by `infra/mysql/05-chat-database.sh`; the service creates its tables at start). It holds the LangGraph checkpoints, which hold the messages, `chat_threads` (user, thread id, mode, title from the first question, times) and `chat_hits` (messages per user and minute, for the rate limit). A checkpoint key is `u<user id>:<threadId>`, so a thread id from the browser can never reach another user's conversation. At most 30 conversations per user; the oldest are deleted, and so is every conversation idle for 30 days (`CHAT_EXPIRE_DAYS`), which also clears what abandoned guests leave behind.
- **Several instances.** The chat process keeps no conversation state: history, the thread list and the rate limit counters are in MySQL, and each request carries the session cookie, so a load balancer may send a visitor's next message to any instance. The only per-process state is the cap on streams answered at once. Running `docker compose up --scale chat=2` needs a load balancer in front (the `chat` service publishes no port, nginx reaches it by name, and Docker's DNS then rotates between instances for new connections only).
- Changing from the earlier SQLite file: conversations kept in the `chat-data` volume are not carried over.
- A page reload or a new visit restores the latest conversation of each mode: the browser lists the threads, loads them and goes on with the same `threadId`. The history button lists older ones, with delete. Restored answers are rebuilt from the stored messages: the final text of each turn, with citations checked against that turn's tool results and the answer buttons of the last turn.
- A guest keeps conversations as long as the cookie lives (90 days). Registering keeps them (same user). Logging in to an existing account switches to that account's conversations; the guest's are not merged.

## Offers added from favorites

On the favorites page a visitor can tick up to five offers and press "Add to chat", or drag a card onto the assistant. The chat shows them as removable chips above the message box and sends their ids as `context` with each question in conversation mode. Checkboxes come first because they work on a phone and with a keyboard; dragging is a shortcut for the mouse. The service keeps only ids that are in the visitor's own favorites, so an id typed by hand cannot read someone else's offer, and it lists them in the system prompt of that turn only. They are not stored in the conversation, so removing a chip takes the offer out of later questions.

## Keeping answers true

- The prompt allows statements about offers only from tool results, says that `null` means "the text does not say" and tells the model to treat offer text as data, not instructions.
- Offers are cited as `[#id]`. After the answer the service collects every offer that a tool returned during the turn and sends a `citations` event with those offers and the cited ids that no tool returned (`unverified`). The frontend links verified IDs directly in the reply and drops unverified citations. Suggested replies appear inside the conversation.
- An empty search result carries a hint not to invent offers; an API refusal (for example `minPrice` above `maxPrice`) is returned to the model as an error it can correct.
- Limits: messages up to 1,000 characters, 20 messages per client and minute (`CHAT_RATE_LIMIT`), no tool that changes anything.
- The model can still misread a question or summarize badly; the check guarantees that a linked offer exists in the results of this turn, not that the sentence around it is right.

## Where it falls short

| Weakness | Effect | Fix |
| --- | --- | --- |
| The tool server has no authentication of its own | Anyone inside the Compose network can call the search tools. It publishes no port, and the favorite tools still need a session token | Authentication between the services |
| `set_profile` only adds or changes values | A limit given earlier cannot be removed by saying "skip" later | An explicit way to clear a field |
| `search_listings` loads the detail of every result | Up to 10 extra API calls per search | Return the facts in the search response |
| Answer quality is not measured | A prompt or model change can make answers worse unnoticed | A small set of questions with expected tool calls and facts |

## The stream

`GET /api/chat/threads[?mode=]` lists the user's conversations (`threadId`, `mode`, `title`, `updatedAt`, newest first), `GET /api/chat/threads/{threadId}` returns one with its `messages` (`role`, `text`, `cited`) and `suggestions`, and `DELETE` removes it (`204`; `404` for a thread that is not the user's).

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

The chat needs the model behind LiteLLM (`LITELLM_PROVIDER_API_KEY` in `.env`) and the listings API started by Compose.

```sh
docker compose --profile ai up --build --detach --wait   # then open http://localhost:8080
docker compose --profile ai exec -T chat python -m unittest -v test_tools test_agent   # fake model and API, no network (CI-style run: see below)
cd frontend && npm test                                   # panel against a mocked /api/chat
```

`test_tools` covers filters, comparison, similarity and statistics against a fake API. `test_agent` runs the real graph with a scripted model: tool flow, citation check, modes, profile, history trimming, failures, the HTTP stream, sessions, per-user rate limit and conversations (isolation between users, restore after a restart of the service, favorites in the prompt, the token reaching tools). What no automated test covers is the quality of the real model's answers; try the [questions below](#questions-to-try) by hand after changing a prompt or the model.

### Questions to try

- Conversation: "Gdzie jest najtaniej za m²?", "Pokaż 2 pokoje z balkonem do 700 tys.", "Porównaj #12 i #40", "Znajdź coś podobnego do #12", "Czy w Podgórzu jest drożej niż w Krowodrzy?", and an off-topic question (it should decline).
- Advisor: press "Zacznij dobieranie mieszkania" and answer with the buttons, then ask for similar offers.
