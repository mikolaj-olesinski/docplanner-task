# Workers

The `worker/` folder holds the Python code that runs in the background: it imports offers from the portals and enriches their descriptions with an LLM. This guide explains what each worker does, when it runs, and what happens step by step. For the whole system see [Architecture](architecture.md). For queues, schema, and dashboards see [Infrastructure](infrastructure.md).

## At a glance

A worker is a [Celery](https://docs.celeryq.dev/) process that waits for tasks in a RabbitMQ queue and runs them one at a time. It does nothing on its own: a task has to be published first.

```mermaid
flowchart LR
    Op(["Operator"]) -->|"scripts/import.sh"| CLI["pipeline.py CLI<br/>publishes tasks"]
    CLI -->|"listings.import.otodom"| QO[("queue")]
    CLI -->|"listings.import.olx"| QX[("queue")]
    QO --> WO["worker-otodom"]
    QX --> WX["worker-olx"]
    WO -->|"pages"| Otodom["otodom.pl"]
    WX -->|"pages"| OLX["olx.pl"]
    WO & WX -->|"photos"| Vol[("photos-data volume")]
    WO & WX -->|"one transaction"| DB[("MySQL")]
    WO & WX -->|"after a successful import"| QE[("listings.enrich")]
    QE --> WE["worker-enrich"]
    WE -->|"one call per offer"| LLM["LiteLLM proxy"]
    WE -->|"facts and Markdown"| DB
    WO & WX & WE -.->|"rejected tasks"| DLQ[("listings.failed")]
```

| Worker | Compose service | Queue | Job |
| --- | --- | --- | --- |
| Otodom importer | `worker-otodom` | `listings.import.otodom` | Reads Otodom, writes listings and photos |
| OLX importer | `worker-olx` | `listings.import.olx` | Reads OLX, writes listings and photos |
| Enrichment | `worker-enrich` (profile `ai`) | `listings.enrich` | Adds facts and Markdown from the description |

All three services are built from the same image (`worker/Dockerfile`). The environment variable `LISTINGS_QUEUE` and the start command decide which queue a container serves. Each runs one task at a time (`--concurrency=1`).

## When does a worker run?

| Trigger | What happens |
| --- | --- |
| `scripts/import.sh [otodom \| olx \| all]` | Publishes one import task per source and prints its run ID. This is the only way to start an import. There is no scheduler. |
| A successful live import | The import worker publishes one enrichment task at the end (`request_enrichment`). Offline imports do not. |
| `docker compose exec -T worker-enrich python -m enrich [--limit N]` | Publishes an enrichment task by hand. |

The script and the commands only publish a task and return. The work happens later in the worker container, so the command finishes at once while an import takes about two minutes.

## Files

| File | Role |
| --- | --- |
| `pipeline.py` | Celery app, queue definitions, the `import_source` task, retries, database writes, and the CLI that publishes tasks |
| `sources.py` | Registry of sources (queue, pages, sample size), the fixed-seed sample, and `read_source` |
| `web.py` | The only HTTP client for portal pages: delay, user agent, and extraction of the JSON embedded in a page |
| `otodom.py`, `olx.py` | One adapter per portal: find offers, parse one offer into a `Listing` |
| `listing.py` | The shared `Listing` record and the cleaning functions (numbers, text, rooms, floor, photo URLs) |
| `photos.py` | Downloads photos into the volume |
| `enrich.py` | The enrichment task: selection, prompt, validation, Markdown rendering, storage |
| `fixtures/` | Synthetic offers in each portal's JSON shape, used by `--offline` and by tests |
| `test_sources.py`, `test_enrich.py`, `test_integration.py` | Unit tests, enrichment tests without model calls, and tests against real RabbitMQ and MySQL |

## Import

### Sequence

```mermaid
sequenceDiagram
    actor Op as Operator
    participant CLI as pipeline.py CLI
    participant MQ as RabbitMQ
    participant W as Import worker
    participant P as Portal
    participant C as Photo CDN
    participant DB as MySQL

    Op->>CLI: scripts/import.sh
    CLI->>MQ: publish task to the source queue
    CLI-->>Op: run ID
    MQ->>W: deliver task
    W->>P: search pages
    W->>P: offer pages (Otodom only)
    Note over W: sample 50, parse, normalize
    W->>C: download photos
    W->>DB: BEGIN, insert import_runs, upsert listings, replace photos, COMMIT
    W->>MQ: ack the task
    W->>MQ: publish enrichment task
```

The task is acknowledged only after the commit (`acks_late`). If the worker dies in between, RabbitMQ delivers the task again, and the run ID makes the second delivery harmless.

### Step 1: fetching (`sources.py`, `web.py`, adapters)

`read_source` asks the adapter for raw offers and a parse function, then turns each raw record into a `Listing`.

```mermaid
flowchart TD
    Start["read_source(name)"] --> Live{"offline?"}
    Live -->|"yes"| Fix["read fixtures/name.json"]
    Live -->|"no"| Which{"source"}
    Which -->|"otodom"| S1["3 search pages: collect offer slugs<br/>keep estate = FLAT"]
    S1 --> S2["fixed-seed sample of 50 slugs"]
    S2 --> S3["fetch each offer page<br/>a failed page becomes None"]
    Which -->|"olx"| O1["2 search pages: each holds about 50 full offers"]
    O1 --> O2["fixed-seed sample of 50 offers"]
    Fix & S3 & O2 --> Parse["parse_offer for every record"]
    Parse --> Batch["SourceBatch<br/>fetched, rejected, listings"]
```

- **One HTTP function.** `web.get` waits at least 1.5 seconds since the previous request, sends a browser user agent (the portals serve the full page only to browsers), and turns HTTP errors and timeouts into `SourceUnavailable`, which triggers a retry.
- **No HTML scraping.** Both portals embed the offer data as JSON in the page: `__NEXT_DATA__` on Otodom and `__PRERENDERED_STATE__` on OLX. `web.py` cuts the JSON out with a regular expression and parses it. If the marker is missing, the page is treated as unavailable.
- **Otodom needs two levels**: search pages give the offer slugs, and each offer has its own page with the description and coordinates. That is about 52 requests, so about 80 seconds of polite waiting. Developer projects (`INVESTMENT`) are skipped because they have no single price or area.
- **OLX needs one level**: a search page already contains full offers, so about 2 requests are enough.
- **The sample is repeatable.** `sample()` draws 50 offers with a fixed seed. The same candidate list gives the same sample, which makes runs comparable but means it is not a full crawl.
- **Bad records cost one offer.** A detail page that fails becomes `None` and counts as rejected. A record without an ID, title, or URL is rejected by `parse_offer`.

### Step 2: normalization (`listing.py`)

Every adapter returns the same `Listing`. The cleaning functions follow one rule: **an unknown value stays `None`, never `0` or an empty string**.

| Input | Function | Result |
| --- | --- | --- |
| `569000`, `"44,47"`, `"abc"`, `0` | `decimal` | `569000`, `44.47`, `None`, `None` |
| HTML description | `clean_text` | Plain paragraphs, entities decoded, `None` if empty |
| `"two"`, `"2"`, `"more"` | `rooms` | `2`, `2`, `None` |
| `"floor_3"`, `"ground_floor"`, `"floor_10+"` | `floor` | `3`, `0`, `None` |
| Any market value | `market` | `primary`, `secondary`, or `None` |
| ISO date with a zone | `timestamp` | UTC without a zone, because MySQL `DATETIME` has none |
| Photo URL list | `photo_urls` | One CDN size (`;s=1280x1024`), no duplicates, at most 10 |

Other source-specific rules:

- OLX prices count only when the currency is PLN.
- OLX coordinates may be an approximate pin. The adapter keeps that fact in `source_fields.approximateLocation`.
- Otodom offers copied from OLX carry `cross_listing_ref` (for example `olx:1115289984`), which links the pair.
- Selected raw fields go into `source_fields` (JSON) so the parser can be fixed later without fetching again. Contact details and seller names are never read.

### Step 3: photos (`photos.py`)

Photos are downloaded **before** the database transaction, so the transaction stays short.

- The file path is `<source>/<external_id>/<sha256 of the URL>.jpg` in the `photos-data` volume. A file that already exists is not downloaded again, even when the order of photos changed.
- The CDN gets its own 0.25 second pause. A file must be an image and at most 5 MiB.
- A file is written as `.part` and then renamed, so a crash never leaves a half-written photo under its final name.
- A failed photo keeps its CDN URL and gets `local_path = NULL`. The API falls back to the CDN address.
- Offline imports record only the URLs.

### Step 4: storing (`store_run` in `pipeline.py`)

One transaction does all of this, and a failure rolls everything back:

1. Insert the run into `import_runs`. Its primary key is the Celery task ID.
2. If that ID already exists, the task was processed before: return the stored status and write nothing else.
3. Upsert the listings with `INSERT ... ON DUPLICATE KEY UPDATE` on `(source, external_id)`.
4. Replace each affected listing's photo rows (delete, then insert).
5. Commit.

| Table | Written by an import |
| --- | --- |
| `import_runs` | One row per run: status, attempts, fetched, saved, rejected, photos stored, error, worker, start time |
| `listings` | One row per offer. A repeated import updates it. `last_run_id` points at the run that touched it |
| `listing_photos` | Up to 10 rows per offer, `position 0` is the main photo |

### Failures and retries

```mermaid
flowchart TD
    T["Task delivered"] --> A["Attempt n"]
    A -->|"success"| OK["Commit, then ack"]
    A -->|"SourceUnavailable or transient MySQL error"| R{"retries left?"}
    R -->|"yes: attempts 1 and 2"| D["Wait 2 s, then 4 s<br/>back to the same source queue"] --> A
    R -->|"no: attempt 3"| F["Record a failed run in import_runs"]
    F --> X["Reject without requeue"]
    X --> DLQ[("listings.failed")]
    A -->|"any other exception"| U["Not acknowledged, no run row<br/>reaches listings.failed"]
```

- **Retried:** source errors (HTTP failure, timeout, missing page data) and transient MySQL errors (lost connection, deadlock, lock wait timeout). A permanent error such as a wrong column would not be fixed by waiting, so it is not retried.
- **Delays:** 2 seconds after the first attempt and 4 seconds after the second. The retry names the source queue explicitly, because otherwise Celery would send it to the default queue.
- **After the third attempt** the worker records a `failed` run and rejects the message to `listings.failed`, where it can be inspected in RabbitMQ Management.
- **Simulating it:** `scripts/import.sh otodom --offline --fail-attempts 1` makes the first attempt fail on purpose.

### Why this design

- **One queue and one worker per source.** A slow, blocked, or retrying portal never delays the other one, and each site sees one slow client.
- **Queue instead of a script.** An import takes minutes and can fail. A queue gives retries, a dead-letter queue, and visible state without a long-running web request.
- **Idempotent writes.** At-least-once delivery means a task may run twice. The upsert and the run ID make that safe.

## Enrichment (`enrich.py`)

The enrichment worker reads each offer's description once, asks an LLM for structured facts and layout hints, and stores the result. The API and the frontend read the stored rows, so a page view never calls a model.

### Flow

```mermaid
flowchart TD
    T["Task listings.enrich"] --> Sel["pending(): offers with a description<br/>that are new, changed, or failed before"]
    Sel --> Pool["4 threads, one offer each"]
    Pool --> Split["split_units: non-empty lines,<br/>long lines cut at sentence ends"]
    Split --> Num["number the lines as [1] text<br/>cut at 6000 characters"]
    Num --> LLM["LiteLLM alias listings-llm<br/>temperature 0, structured output"]
    LLM --> Val{"valid Extraction?"}
    Val -->|"no, once more"| LLM
    Val -->|"no, again"| Fail["status failed with the error"]
    Val -->|"yes"| MD["render_markdown from the original lines"]
    MD --> Row["status succeeded"]
    LLM -->|"budget exceeded"| Stop["set the stop flag<br/>remaining offers return at once"]
    Row & Fail --> Up["upsert listing_enrichment"]
    Up --> Run["insert enrichment_runs"]
```

### What gets selected

`pending()` takes offers that have a description and are not user-published (`source <> 'manual'`) and where either of these holds:

- there is no enrichment row yet, or its last status was `failed`,
- the stored `source_hash` differs from the SHA-256 of the current title and description, meaning the text changed.

An unchanged offer is never sent again, which is what keeps the model cost low on repeated imports.

### What the model does and does not do

The model never writes text. It gets the description as numbered lines and answers with a validated `Extraction`:

| Field | Meaning |
| --- | --- |
| `headings` | Numbers of lines that are section headings |
| `bullets` | Numbers of lines that are items of an enumeration |
| `balcony`, `parking`, `elevator` | `true` or `false` only when the text says so, otherwise `null` |
| `monthly_fee_pln` | Monthly building fee, 0 to 100,000 |
| `property_condition` | `to_renovate`, `good`, `renovated`, `new`, or `null` |
| `highlights` | Up to 8 label and value rows for the "key features" table |

Silence is `null`, not `false`: "no balcony mentioned" is not "no balcony". The program builds `description_md` from the original lines: bold headings, `-` bullets, and sentence pieces re-joined into paragraphs. Only list markers and `**` are stripped, so no word can change.

### Reliability and cost controls

- **Validation.** The output must match the Pydantic schema. If the model answers in prose, the offer gets one more attempt, then is stored as `failed` with the error.
- **One bad offer never stops the batch.** `extract` returns an outcome instead of raising. Failed offers are retried by the next run.
- **Budget stop.** When the gateway reports that the spending limit is used up, the first thread sets a shared flag and the other offers return without calling the model. Those offers are not written, so the next run picks them up after the limit is raised.
- **Size limit.** Only the first 6,000 characters are sent. The rest is shown as plain paragraphs.
- **Task retries.** The task itself has `max_retries=0`: the next run is the retry.

### What gets stored

| Table | Content |
| --- | --- |
| `listing_enrichment` | One row per offer: hash, status, model, `description_md`, facts, highlights, error, token counts |
| `enrichment_runs` | One row per task: selected, succeeded, failed, tokens, model, start and end |

## Run and check

```sh
cp .env.example .env
docker compose up --build --detach --wait          # importers
docker compose --profile ai up --build --detach --wait   # adds the enrichment worker
scripts/import.sh all --offline                    # synthetic data, no network
scripts/import.sh                                  # live, about 2 minutes
docker compose logs --follow worker-otodom
docker compose exec -T worker-enrich python -m enrich --limit 5
```

Tests use only synthetic fixtures:

```sh
docker compose exec -T worker-otodom python -m unittest -v test_sources test_integration
docker compose exec -T worker-enrich python -m unittest -v test_enrich
```

The Grafana dashboards "Listing imports" and "LLM enrichment" read `import_runs`, `enrichment_runs`, and `listing_enrichment`. "Queues and workers" shows consumers per queue and dead-lettered jobs.

## Limits to know

- Imports start only by hand. A schedule would be one cron entry or Celery Beat running the same command.
- Each import reads a fixed sample of 50 offers per portal, not every offer.
- The 1.5 second delay is a per-process limit. Several workers on one source would multiply the request rate, so scaling a source out needs a shared rate limiter.
- Otodom offer pages are fetched one after another, which is the main cost of an import.
- Photos live in a local volume, so workers and API must share one host or move to object storage.
- A parser depends on the portals' embedded JSON. A format change shows up as rejected offers or `SourceUnavailable`.
- Enrichment stores the model name but not a prompt version, and the extracted facts are not yet checked against a hand-labelled sample. See [Next steps](roadmap.md).
