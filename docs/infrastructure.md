# Import infrastructure

The Compose stack imports real offers from Otodom and OLX through RabbitMQ. Each source has its own queue and its own Python worker. The ASP.NET Core API reads the normalized listings; see the [API guide](api.md). [Data sources](data-sources.md) explains why these two portals were chosen and under which conditions their data is used.

```mermaid
flowchart LR
    CLI["scripts/import.sh"] --> Exchange["RabbitMQ · listings exchange"]
    Exchange --> QO["queue · listings.import.otodom"]
    Exchange --> QX["queue · listings.import.olx"]
    QO --> WO["worker-otodom · Celery"]
    QX --> WX["worker-olx · Celery"]
    Otodom["otodom.pl"] --> WO
    OLX["olx.pl"] --> WX
    WO & WX -->|"retry with a delay"| Exchange
    WO & WX -->|"reject after last attempt"| Failed["queue · listings.failed"]
    WO & WX -->|"upsert listings and run result"| DB[("MySQL")]
    Rabbit["RabbitMQ metrics"] --> Prom["Prometheus"]
    DB --> Grafana["Grafana"]
    Prom --> Grafana
```

## Why one queue and one worker per source

- **Isolation.** Otodom needs about 52 page requests per import and OLX about 2. A slow, blocked, or retrying source never delays the other one.
- **Politeness per site.** Each worker runs one job at a time and pauses 1.5 seconds between its requests, so each site sees a single, slow client.
- **Visible state.** Queue depth, consumers, and acknowledgements in Grafana map directly to one source and one worker.

Adding a source means adding an adapter, one entry in `SOURCES` (`worker/sources.py`), and one worker service in `compose.yaml`.

## What happens to an import

1. `scripts/import.sh` publishes a persistent task for each source to its own quorum queue and prints the run ID. RabbitMQ confirms publication.
2. The source's worker takes the task. The adapter reads the JSON that the portal embeds in its pages, draws the sample with a fixed seed, and normalizes each offer into one `Listing` record (`worker/listing.py`). Offers without an ID, title, or URL are counted as rejected.
3. MySQL records the run and upserts listings in one transaction. The listing identity is `(source, external_id)`, so a repeated import updates offers instead of duplicating them. A replay with the same run ID leaves its result unchanged. Celery acknowledges the task after the transaction commits.
4. A source error (HTTP failure, timeout, missing page data) or a transient MySQL error gets up to two retries, with delays of two and four seconds handled by RabbitMQ. Retries stay on the source's queue. After the third failed attempt, the worker records the terminal result and rejects the message to the dead-letter queue `listings.failed`.

## Data model

`infra/mysql/01-schema.sql` defines three tables.

- `listings` holds one row per offer: price, price per m², area, rooms, floor, market, advertiser type, city, district, coordinates, description, a link to the original offer, and selected raw fields (`source_fields`, JSON) for audit and re-parsing. Missing values are `NULL`. The adapters skip dedicated contact fields, but the advertiser’s description is retained.
- `listing_photos` holds up to 10 photos per offer in the portal's order; position 0 is the main photo. Each row keeps the CDN URL (`source_url`) and the file in the local photo volume (`local_path`, relative to `/data/photos`). `local_path` is `NULL` when a download failed or the import ran offline.
- `import_runs` holds one row per job: source, worker, attempts, counts (including photos stored), error, and the start and end of the last attempt.

### Photos

The worker downloads photos after reading the offers and before the database transaction, so the transaction stays short. Files are written to the `photos-data` Docker volume as `<source>/<external_id>/<url-sha256>.jpg`, at most 1280×1024 as served by the CDN. The API mounts the volume read-only. A repeat import updates display positions and reuses files by URL, so reordering a gallery keeps each file paired with its source URL. Older numeric filenames remain usable until the corresponding offer is reimported online. The CDN gets its own 0.25-second pause between requests. The volume never enters Git, and `data/photos/` is ignored in case photos are exported to the working tree. A full import stores about 890 photos, roughly 85 MiB.

| Index | Query it serves |
| --- | --- |
| `UNIQUE (source, external_id)` | Upsert on repeated imports without duplicates |
| `(city, area_m2)` | City equality plus an area range, e.g. Kraków 40–80 m² |
| `(city, price_pln)` | City equality plus a price range or price sort |
| `(cross_listing_ref)` | Matching Otodom offers that name the OLX offer they were copied from |
| `FULLTEXT (title, description) WITH PARSER ngram` | Text search in Polish without a stemmer |

MySQL runs with `--innodb-ft-enable-stopword=OFF` (see `compose.yaml`). With InnoDB's default English stopword list the ngram parser silently leaves out every two-letter token that contains an `a` or an `i`, so words such as `garaż` or `balkon` could not be found. The setting applies when text is indexed. If the volume was created before this setting, rebuild the index once: `ALTER TABLE listings DROP INDEX listings_text, ADD FULLTEXT KEY listings_text (title, description) WITH PARSER ngram;`.

The database uses the `utf8mb4_0900_ai_ci` collation, so a search for "krakow" matches "Kraków".

## Run locally

Use Docker Engine with the [Docker Compose plugin](https://docs.docker.com/compose/install/). The default services include the API and frontend. Enable the `ai` or `monitoring` profile for the optional services.

```sh
cp .env.example .env
docker compose up --build --detach --wait
scripts/import.sh            # both sources from the live sites, about 2 minutes
scripts/import.sh olx        # one source
scripts/import.sh all --offline              # synthetic fixtures, no network
scripts/import.sh otodom --offline --fail-attempts 1   # simulate an outage and a retry
```

Each command prints one run ID per source. The tests use only the synthetic fixtures:

```sh
docker compose exec -T worker-otodom python -m unittest -v test_sources test_enrich test_integration
```

The integration tests cover an import by each worker, recovery after a retry, a repeated import without duplicate listings, cross-listing detection, a terminal failure, and an unexpected task exception. Both failure cases reach the dead-letter queue. Run them on a separate stack or volume if you want a demo database with only real offers, because the fixture offers are stored like any other.

## Dashboards

Start `docker compose --profile monitoring up --build --detach --wait`. Open Grafana at `http://127.0.0.1:3000` (or `GRAFANA_PORT` from `.env`) with user `admin` and `GRAFANA_ADMIN_PASSWORD`.

| Dashboard | Shows | Data source |
| --- | --- | --- |
| [Listing imports](http://127.0.0.1:3000/d/listings-imports) | Totals by source, runs by worker with retries and duration, recent runs with errors | MySQL `import_runs` |
| [Listings data](http://127.0.0.1:3000/d/listings-data) | Listing count, cross-listed pairs, the Kraków 40–80 m² count, photos stored, missing values and photos per listing by source, price per m² by district, area bands, table and index size | MySQL `listings` |
| [LLM enrichment](http://127.0.0.1:3000/d/listings-enrichment) | Coverage, extracted facts (yes, no, unknown), tokens per model, recent runs, recent failures | MySQL `listing_enrichment`, `enrichment_runs` |
| [Queues and workers](http://127.0.0.1:3000/d/listings-queues) | Consumers per queue (a worker is online when its queue has one), dead-lettered jobs, queue depth, delivery and acknowledgement rates, broker connections and memory | Prometheus, scraping RabbitMQ's built-in exporter |
| [Resource usage](http://127.0.0.1:3000/d/listings-resources) | CPU, memory and network per Compose service (database, API, workers, chat, gateway, frontend), now and over time | Prometheus, scraping cAdvisor |

Grafana reads MySQL as `grafana_reader`, which can only select from `import_runs`, `listings`, `listing_photos`, `listing_enrichment`, and `enrichment_runs`. [RabbitMQ Management](http://127.0.0.1:15672) remains available with `RABBITMQ_USER` and `RABBITMQ_PASSWORD` for inspecting individual messages.

cAdvisor reads the host's cgroups through read-only mounts of `/`, `/sys`, `/var/run` and `/var/lib/docker`, so it needs a Docker host with those paths. It shows containers only, not request latency or query times; those would need metrics from the API and a MySQL exporter.

Worker metrics come from RabbitMQ and `import_runs` rather than from Celery events. The common Celery exporter declares transient non-exclusive queues, which RabbitMQ 4 no longer permits by default.

Run `docker compose --profile ai --profile monitoring down` to stop the stack and keep local data. Add `--volumes` only to reset the demo database and files. MySQL creates the tables and the Grafana user only when its volume is first initialized, so an existing volume needs any new schema changes applied explicitly. Grafana and RabbitMQ Management bind to loopback. MySQL, Prometheus, and AMQP stay on the Compose network.

## Upgrade an existing database for user-published offers

A new MySQL volume already runs `infra/mysql/03-manual-listings.sql` on startup. For an existing volume that already has the account tables, apply the script before starting the updated API. It keeps existing listings, accounts, favorites and photos. Restart the enrichment worker with the updated code so its next job selects imported offers only.

```sh
docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --user=root listings' \
  < infra/mysql/03-manual-listings.sql
```

## Upgrade an existing database for the log-in lock

A new MySQL volume runs `infra/mysql/04-login-throttle.sql` on startup. An existing volume needs it once, before the updated API starts (the API reads `users.failed_logins`):

```sh
docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --user=root listings' \
  < infra/mysql/04-login-throttle.sql
```

## Upgrade an existing database for the chat

The chat service now keeps its conversations in a `chat` MySQL database instead of a SQLite file. A new MySQL volume creates the database and the `chat` user on startup (`infra/mysql/05-chat-database.sh`). An existing volume needs it once. Add `CHAT_DB_PASSWORD` to `.env` (see `.env.example`), recreate `mysql` so it sees the variable, and run the script inside it:

```sh
docker compose up --detach mysql
docker compose exec -T mysql sh < infra/mysql/05-chat-database.sh
```

Without this step the `chat` service stops at start with an access error. The old `chat-data` volume is no longer used and can be removed (`docker volume rm`), after which earlier conversations are gone.

## AI gateway (LiteLLM)

Start `docker compose --profile ai up --build --detach --wait` to enable AI services. The `litellm` service runs the [LiteLLM proxy](https://docs.litellm.ai/docs/simple_proxy), an OpenAI-compatible endpoint at `http://127.0.0.1:4000` (or `LITELLM_PORT`). Application code calls one model alias, `listings-llm`, defined in `infra/litellm/config.yaml`. The provider and model come from `.env`, so switching between Anthropic, OpenAI, or a local model needs no code change.

| Setting in `.env` | Meaning |
| --- | --- |
| `LITELLM_MODEL` | Any LiteLLM model string, e.g. `deepseek/deepseek-flash` (default, DeepSeek V4.1 Flash) or `openai/gpt-5-mini` |
| `LITELLM_PROVIDER_API_KEY` | The provider's API key. Leave empty to run the stack without AI. |
| `LITELLM_MASTER_KEY` | The bearer token clients send to the proxy |
| `LITELLM_DB_PASSWORD` | Password of the PostgreSQL database (`litellm-db`) in which the proxy keeps its spend. Letters and digits only. |

### Spending limit

`infra/litellm/config.yaml` sets `max_budget: 5`, a total of **5 USD for everything that goes through the proxy** (chat and enrichment together) within a `budget_duration` of 365 days (LiteLLM insists on a window and starts counting again when it ends; use `30d` for 5 USD a month). When the total is used up the proxy answers every model call with "Budget has been exceeded". The chat then tells the visitor that the limit is reached (search keeps working), and the enrichment run stops without marking the remaining offers as failed, so the next run picks them up after the limit is raised. To allow more, change the number and restart `litellm`.

Notes for the reader:

- LiteLLM enforces the global budget only when it has a database, which is why the `ai` profile now includes a small PostgreSQL service, `litellm-db` (volume `litellm-db-data`). Without it the limit would exist only in memory and be lost on restart.
- The cost of a call is tokens times the model's price in LiteLLM's price list. `deepseek/deepseek-flash` is in that list. A model that is not in the list costs 0, so a limit would never be reached; add `input_cost_per_token` and `output_cost_per_token` to `litellm_params` when you use such a model.
- Spend is written to the database in batches, so the stop can come a little after the limit (seconds to a minute of traffic). Treat 5 USD as a ceiling that is approximately, not exactly, enforced.
- Upgrading an existing stack: `docker compose --profile ai up --detach` creates the new database; the first start of `litellm` takes longer because the proxy applies its migrations.

The proxy starts without a provider key, so the rest of the stack and CI never depend on a paid API. Calls to the model fail until the key is set. Check the proxy, and with a key the model, like this:

```sh
export LITELLM_MASTER_KEY=$(sed -n 's/^LITELLM_MASTER_KEY=//p' .env)
python3 scripts/check-litellm.py http://127.0.0.1:4000
python3 scripts/check-litellm.py http://127.0.0.1:4000 --completion
```

Message logging is disabled at the proxy. When enrichment runs against a remote model provider, the worker sends the listing title and description to that provider.

## LLM enrichment

`worker-enrich` consumes the queue `listings.enrich`. A successful online import queues one task that waits until the AI worker is running; `docker compose exec -T worker-enrich python -m enrich` queues one by hand (`--limit 5` for a trial). The task selects offers with a description that were never processed, failed before, or whose title or description changed (compared by SHA-256), and sends each one to the `listings-llm` alias through LangChain. The model returns a Pydantic-validated `Extraction`:

- `headings` and `bullets`: the numbers of the description lines that are section headings and enumeration items. The model never rewrites text. The program builds `description_md` from the original lines (bold headings, `-` bullets, long lines cut at sentence ends), so no word can change. Descriptions longer than 6,000 characters are sent cut; the rest shows as plain paragraphs.
- `balcony`, `parking`, `elevator`, `monthly_fee_pln`, `property_condition`: filled only when the text states it. `NULL` means the description does not say, which is different from "no".
- `highlights`: up to 8 label and value rows for the "key features" table.

Results go to `listing_enrichment` (one row per offer) and one row per task to `enrichment_runs`. Four offers are processed in parallel; one failing offer is recorded with its error and retried by the next run, and does not stop the others. The API and the frontend read the stored rows, so a page view never calls the model. An existing database needs the two new tables from `infra/mysql/01-schema.sql` (and the two grants in `02-grafana-reader.sh`), or a fresh volume.

```sh
docker compose --profile ai exec -T worker-enrich python -m unittest -v test_enrich   # no model calls
```

## Scheduling

The CLI is the entry point today. A single cron entry or one Celery Beat instance could submit one job per source. Cadence should follow how often offers change and the operator's terms.

GitHub Actions runs the Compose integration tests, checks the listing and detail through nginx, and verifies the provisioned dashboards on pull requests and pushes to `main`. The .NET verification job runs in parallel. The API container is published on `main` after both verification jobs pass.
