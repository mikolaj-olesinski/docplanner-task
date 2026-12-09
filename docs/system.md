# The whole system

How the parts connect, why they are split this way, where the design falls short, how it is tested, and how a change reaches a container image. Each part has its own guide: [backend](backend.md), [frontend](frontend.md), [AI chat](chat.md), [infrastructure](infrastructure.md).

## In one paragraph

Python workers read apartment offers from Otodom and OLX and store them in MySQL, with photos on a shared volume. An ASP.NET Core API serves that data to a Vue app behind nginx. Optional AI services add facts and layout to descriptions and answer questions in a chat. Everything runs with Docker Compose.

## Who talks to whom

```mermaid
flowchart LR
    User["Browser"] -->|"HTTP :8080"| Nginx["frontend: nginx + Vue build"]
    Nginx -->|"/api"| API["api: ASP.NET Core"]
    Nginx -->|"/api/chat, SSE"| Chat["chat: LangGraph"]

    CLI["scripts/import.sh"] -->|"publish task"| MQ["rabbitmq"]
    MQ --> WO["worker-otodom"]
    MQ --> WX["worker-olx"]
    MQ --> WE["worker-enrich (ai)"]
    WO & WX -->|"HTTPS"| Portals["Otodom, OLX"]

    WO & WX & WE -->|"SQL write"| DB[("mysql")]
    API -->|"SQL read and write"| DB
    Chat -->|"database chat"| DB
    WO & WX -->|"write"| Photos[("photos volume")]
    API -->|"read only"| Photos

    Chat -->|"MCP"| MCP["listings-mcp (ai)"]
    MCP -->|"HTTP"| API
    Chat -->|"GET /api/me"| API
    Chat & WE --> LLM["litellm (ai)"] --> Provider["model provider"]
    LLM --- PG[("litellm-db: spend")]

    Prom["prometheus (monitoring)"] -->|"scrape"| MQ
    Grafana["grafana (monitoring)"] --> Prom
    Grafana -->|"read-only user"| DB
```

| Connection | Protocol | Why this one |
| --- | --- | --- |
| Browser to API | HTTP and JSON through nginx | One origin: no CORS, simple cookie |
| Browser to chat | Server-Sent Events | The answer streams in one direction, so WebSockets are not needed |
| CLI to workers | RabbitMQ message | The import is slow and can fail. It must not depend on the caller staying connected |
| Workers to API | None. They share the database | Simple, but the schema is a shared contract |
| Chat to data | Only through the API | The model never writes SQL and gets the same rules as the browser |

## Three flows to be able to tell

1. **Import.** `scripts/import.sh` publishes one task per source. The source's worker fetches pages, normalizes offers, downloads photos, writes everything in one transaction, then acknowledges the message. Failures are retried twice and then go to `listings.failed`.
2. **Search.** The Vue app writes filters into the URL, calls `GET /api/listings`, and the API builds parameterized SQL, counts, and returns one page.
3. **Chat.** The browser posts a question. The agent calls the model, the model asks for a tool, the tool calls the API, and the answer streams back. Only offers returned by a tool become links.

## Why it is split this way

| Decision | Reason | Alternative and why not now |
| --- | --- | --- |
| Importing is separate from the API | A slow or broken portal cannot slow down browsing | A background task inside the API would share its resources and restarts |
| A queue with one worker per source | One source failing or being slow does not block the other, and tasks survive restarts | Cron running a script has no retry or dead-letter queue |
| Python for scraping and AI, C# for the API | Libraries fit the job, and the backend language was agreed | One language would be simpler to hire for and to run |
| MySQL for data and full-text search | One system to run, enough at this size | Elasticsearch searches better but adds a second copy of the data to keep in step |
| Photos on a volume | No external service in a prototype | Object storage and a CDN are needed with more than one host |
| AI in an optional profile | The product works without a model, key, or cost | Required AI would break the demo without a provider |
| A gateway (LiteLLM) before the model | Change provider in `.env`, one spending limit for everything | Calling a provider directly ties code to it |
| A modular system in Compose, not Kubernetes | One command to run for a reviewer | An orchestrator is justified only with several hosts |

## Where the architecture falls short

| Weakness | Effect | Fix |
| --- | --- | --- |
| One MySQL for everything, no backups | One failure stops the product and loses data | Managed database with backups and a replica |
| Services share one database account (API and workers) | A bug in one can damage the other's tables | A user per service with only the grants it needs |
| The schema is a shared contract with init scripts only | A change must be coordinated by hand | A migration tool run before deployment |
| Photos on a local volume | API and workers must be on the same host | Object storage plus CDN |
| Imports start by hand | Data goes stale and offers that disappeared are not marked | A scheduler, and a `last_seen` rule to hide old offers |
| Scraping parses JSON embedded in portal pages | A portal redesign breaks the import | Alerts on rejected and missing fields, or an official feed |
| Cross-source duplicates are stored twice | A user can see the same flat twice | See the section below |
| Metrics cover queues and database content only | API latency and errors are invisible | OpenTelemetry in the API and chat, alerts |
| No TLS, no security headers in nginx | Fine on localhost, not in public | TLS at the proxy, CSP and related headers |

## Trade-offs with imperfect data

**Duplicates.** The same offer imported twice from one source is one row, thanks to `UNIQUE (source, external_id)`. Across sources, Otodom sometimes names the OLX offer it was copied from. The importer stores that as `cross_listing_ref` and a Grafana panel counts the pairs, but the list does not merge them yet. Next step: show one card for a known pair. Guessing duplicates from price, area, and location is riskier: two identical flats in one new building are real, separate offers. A wrong merge hides an offer, which is worse than showing it twice.

**AI facts.** The model can misread a description. The design limits the damage: unknown stays `NULL`, the original text is always shown, the model only marks line numbers for layout so it cannot change words, and the page says a model extracted the facts. There is no hand-labelled test set yet, so the accuracy is not measured.

**Missing portal data.** A missing value is `NULL` everywhere. Filters then exclude the offer, which is honest but hides offers the user might want.

## How it is tested

| Layer | Tool | What it proves | Gap |
| --- | --- | --- | --- |
| API | xUnit with a real MySQL (Testcontainers) | Search, accounts, ownership, concurrency, the OpenAPI contract | No load tests |
| Parsers and enrichment | `unittest` with synthetic fixtures and a fake model | Normalization, edge values, failure handling | Fixtures do not notice that a portal changed |
| Pipeline | Integration test in Compose | Retry, replay without duplicates, dead-letter queue | Offline fixtures, no real portal |
| Chat | `unittest` with a scripted model | Tool flow, citation check, isolation between users, limits | Quality of real model answers |
| Frontend | Playwright against a mocked API, desktop and phone | User flows | Mocks can drift from the API |
| Whole stack | CI smoke test through nginx | Listings, detail, and a photo are served | No browser clicks the real stack |

How I would add a test for a new feature: start with the layer that holds the rule. A new filter needs an API test with seeded rows, a Playwright test that the control reaches the URL and the request, and an updated `docs/openapi.json`.

## CI/CD

One workflow, [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), runs on every pull request and on every push to `main`.

```mermaid
flowchart LR
    T["pull request or push to main"] --> V["verify<br/>format, build, API tests,<br/>publish, health smoke test"]
    T --> P["python-lint<br/>ruff check and format"]
    T --> F["frontend<br/>type check, build, Playwright"]
    T --> I["import-integration<br/>Compose up, worker tests,<br/>smoke test, chat tests,<br/>Grafana and LiteLLM checks"]
    V --> D["deliver (push to main only)<br/>build image from the tested build,<br/>smoke test, push to GHCR"]
    I --> D
```

| Choice | Reason |
| --- | --- |
| Four independent jobs | Faster feedback, and a failure points at one area |
| The image is built from the artifact that `verify` tested | What ships is what was tested, with no second compilation |
| Tags `sha-<commit>` and `main` | The first is fixed and can be rolled back to, the second follows the latest |
| Actions pinned to commit SHAs, images and tools to versions | A changed upstream tag cannot silently change the build |
| `permissions: contents: read`, `packages: write` only for delivery | Least privilege for the workflow token |
| A new push cancels the older run of the same branch | No wasted runs |
| CI uses `.env.example` and no model key | Tests never cost money and need no secrets |

**Where CI/CD falls short**

- `deliver` waits for `verify` and `import-integration`, but **not** for `frontend` or `python-lint`. An image can be published while those fail.
- Only the API image is published. The frontend, workers, and chat are built from source by Compose.
- This is continuous delivery of an image, not deployment: nothing deploys it to a server.
- No dependency or image vulnerability scan.

## Run it

```sh
cp -n .env.example .env
docker compose up --build --detach --wait
scripts/import.sh all --offline
```

Add `--profile ai` or `--profile monitoring` for the optional services.
