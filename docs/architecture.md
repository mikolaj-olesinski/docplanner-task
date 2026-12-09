# Architecture

The prototype imports real Kraków flat offers from Otodom and OLX, stores them in MySQL, and serves them through an ASP.NET Core API to a Vue frontend. Each part has one job and talks to its neighbours over one channel.

The backend is ASP.NET Core, as agreed with the recruiters for this take-home. The frontend is TypeScript, and the import workers and the chat service are Python.

```mermaid
flowchart LR
    CLI["scripts/import.sh"] -->|"task"| MQ["RabbitMQ"]
    MQ --> WO["worker-otodom"]
    MQ --> WX["worker-olx"]
    WO & WX -->|"upsert"| DB[("MySQL")]
    WO & WX -->|"photo files"| Vol[("photos-data volume")]
    API["ASP.NET Core API"] -->|"SQL"| DB
    API -->|"serves files"| Vol
    UI["Vue frontend · nginx"] -->|"/api"| API
    WE["worker-enrich"] -->|"chain"| LLM["LiteLLM proxy"]
    WE -->|"facts, Markdown"| DB
    MQ --> WE
    UI -->|"/api/chat · SSE"| Chat["chat · LangGraph"]
    Chat -->|"tools"| MCP["listings-mcp"]
    MCP -->|"/api"| API
    Chat --> LLM
    DB --> Grafana
    MQ --> Prom["Prometheus"] --> Grafana
```

## Components

| Component | Where | Role |
| --- | --- | --- |
| Import CLI | `scripts/import.sh` | Publishes one task per source to RabbitMQ and prints the run ID |
| RabbitMQ | `compose.yaml` | One quorum queue per source, a retry path with delays, and the dead-letter queue `listings.failed` |
| Workers | `worker/` | Python and Celery. One worker per source reads the portal, normalizes offers, downloads photos, and writes to MySQL. See the [workers guide](worker.md) |
| MySQL 8 | `infra/mysql/01-schema.sql` | Listings, photos, and import runs. Full-text search with the ngram parser. See the [database guide](database.md) |
| Photo volume | Docker volume `photos-data` | Photo files written by the workers, read by the API |
| API | `src/Docplanner.Listings.Api/` | Search, filters, sorting, paging, details, and photo files. See the [API guide](api.md) and the [backend guide](backend.md) |
| Frontend | `frontend/` | List and detail pages. See the [frontend guide](frontend.md) |
| Grafana and Prometheus | `infra/` | Dashboards for imports, data quality, and queues. See [dashboards](infrastructure.md#dashboards) |
| Enrichment worker | `worker/enrich.py` | Reads each new or changed description through LiteLLM and stores Markdown and structured facts. See [LLM enrichment](infrastructure.md#llm-enrichment) |
| Chat and MCP server | `chat/` | A LangGraph agent with two modes (advisor, conversation) and an MCP server with the listing tools. See [AI chat](chat.md) |
| LiteLLM proxy | `infra/litellm/` | One OpenAI-compatible endpoint for AI features. See [AI gateway](infrastructure.md#ai-gateway-litellm) |

## Import flow

1. The CLI publishes a persistent task for Otodom and one for OLX. Each goes to its own queue.
2. The worker of that source fetches up to three search pages, draws 50 offers with a fixed seed, and reads each offer page. The adapter parses the JSON the portal embeds in the page (`worker/otodom.py`, `worker/olx.py`) and builds one normalized `Listing` (`worker/listing.py`).
3. The worker downloads up to 10 photos per offer into `photos-data` (`worker/photos.py`).
4. In one transaction it upserts the listings by `(source, external_id)`, replaces their photo rows, and records the run in `import_runs`. The task is acknowledged after the commit.
5. On a transient failure the task is retried twice with a delay. After the last attempt the run is recorded as failed and the message goes to `listings.failed`.

Details of queues, retries, and the table design are in the [infrastructure guide](infrastructure.md). The reasons for choosing the two portals and the conditions of use are in [data sources](data-sources.md).

## Read flow

The browser calls the frontend at `/`. nginx serves the built Vue app and forwards `/api` to the API. The API runs parameterized SQL against MySQL and maps rows to the contract in [`openapi.json`](openapi.json). Photo URLs in responses point back at the API (`/api/photos/<stored-relative-path>`), which streams the file from the volume. If the importer could not store a photo, its row has no local path and the response carries the portal CDN address.

## Data rules

- A missing value is `NULL` end to end. The API returns `null`, the UI shows a dash, and filters exclude offers whose value is unknown.
- The adapters skip dedicated seller and contact fields. The preserved description can contain contact details that the advertiser typed into it.
- `source_fields` keeps selected raw fields as JSON, so a parser change can re-read old offers without fetching them again.
- The data and photos stay in local volumes and never enter Git. Tests use synthetic fixtures.

## Current limits

- Compose starts the API on the MySQL network and mounts the photo volume read-only.
- The API uses the importer's MySQL account.
- Imports run on demand from the CLI. There is no scheduler.
- The AI profile runs the enrichment worker and chat through LiteLLM. The monitoring profile adds Prometheus and Grafana.
