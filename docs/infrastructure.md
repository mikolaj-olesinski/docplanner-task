# Import infrastructure

The Compose stack demonstrates queued ingestion with two synthetic sources. The Python worker owns ingestion. The ASP.NET Core project remains the web API and will read normalized listings in a later slice.

```mermaid
flowchart LR
    Enqueue["Manual enqueue"] --> Jobs["RabbitMQ · listings.import"]
    Jobs --> Worker["Python worker · Celery"]
    Sources["Two synthetic sources"] --> Worker
    Worker -->|"retry with a delay"| Jobs
    Worker -->|"reject after last attempt"| Failed["RabbitMQ · listings.failed"]
    Worker -->|"save listings and run result"| DB[("MySQL")]
    DB -->|"read-only import run history"| Grafana["Grafana"]
```

## What happens to an import

1. The enqueue command sends a persistent task for one source and prints its run ID. RabbitMQ confirms publication.
2. One Celery worker container has two execution slots so one source can complete while the other waits for a retry. The worker validates the input and normalizes prices, titles, and source IDs.
3. MySQL records the run and upserts listings in one transaction. The listing identity is `(source, external_id)`. A replay with the same run ID also leaves its existing result unchanged. Celery acknowledges a successful task after the transaction commits.
4. A simulated source outage or a transient MySQL error gets up to two retries, with delays of two and four seconds handled by RabbitMQ. After the third failed attempt, the worker records the terminal result when MySQL is available and rejects the message to the dead-letter queue. RabbitMQ uses a single local node with durable data volumes.
5. Grafana reads the `import_runs` table using a user that can only select from that table. It shows counts by source and recent runs, including the number of attempts and the last error. **Saved** counts rows accepted for upsert in each run. It can exceed the number of distinct listings over repeated imports.

## Run locally

Use Docker Engine with the [Docker Compose plugin](https://docs.docker.com/compose/install/).

```sh
cp .env.example .env
docker compose up --build --detach --wait
docker compose exec -T worker python -m unittest -v test_sources test_integration
```

The integration tests submit five jobs and cover a successful import, recovery after a retry, repeated import without duplicate listings, a terminal failure, and an unexpected task exception. Both failure cases reach the dead-letter queue. The jobs also create data for the dashboard.

- Open [Listing imports](http://127.0.0.1:3000/d/listings-imports) with user `admin` and `GRAFANA_ADMIN_PASSWORD` from `.env`.
- Open [RabbitMQ Management](http://127.0.0.1:15672) with `RABBITMQ_USER` and `RABBITMQ_PASSWORD` from `.env`. Inspect `listings.import` and `listings.failed` under Queues and Streams.

To dispatch the cases individually, run these commands. Each prints a task ID that you can find in Grafana.

```sh
docker compose exec -T worker python -m pipeline sample-a
docker compose exec -T worker python -m pipeline sample-b --fail-attempts 1
docker compose exec -T worker python -m pipeline sample-a --fail-attempts 3
```

Run `docker compose down` to stop the stack and retain local data. MySQL provisions the tables and Grafana user when the volume is initialized. If first-time initialization is interrupted, stop the stack and use a new Compose project name to create a fresh demo volume. Keep the demo credentials local. Grafana and RabbitMQ Management bind to loopback, and MySQL and AMQP use the Compose network.

## Scheduling and real sources

The CLI is the current entry point. When the source adapters are ready, a single cron entry or one Celery Beat instance can submit one job per source. Batch size, retry classification, and cadence should come from the observed source behavior. Add live adapters after probing and verifying source reuse conditions.

Grafana queries MySQL for durable run results. RabbitMQ Management covers queue state today. If the demo needs queue depth and throughput over time, add RabbitMQ's Prometheus exporter and the Prometheus data source to the same Grafana instance. [RabbitMQ monitoring guide](https://www.rabbitmq.com/docs/prometheus)

GitHub Actions runs the Compose integration tests and queries both Grafana panels on pull requests and pushes to `main`. The .NET verification job runs in parallel. The API container is published on `main` after both verification jobs pass.
