# Scaling

How the system would grow, where it breaks first, and in which order to fix it. Nothing here was load tested: the numbers are assumptions to reason with, and the first step in any real case is to measure.

## How to answer a scaling question

1. **Ask what grows.** Offers, visitors, searches per second, sources, or chat messages. Each breaks something different.
2. **Estimate.** Turn it into requests per second and rows.
3. **Follow one request** and name the first thing that saturates.
4. **Fix the cheapest bottleneck first,** and say what it costs.
5. **Say how you would know** it worked: which metric.

## Today

About 100 offers, one host, one MySQL, one API instance, one worker per source with one task at a time.

## What breaks first

```mermaid
flowchart TD
    G{"What grows?"}
    G -->|"offers"| O["search SQL, COUNT, OFFSET,<br/>map cap, recommendations"]
    G -->|"visitors"| V["one API instance,<br/>database connections, photo serving"]
    G -->|"sources or refresh rate"| S["one-by-one page fetching,<br/>portal rate limits"]
    G -->|"chat and AI use"| A["model cost and latency,<br/>8 streams per chat instance"]
```

## Scenario: 1,000,000 offers

| Bottleneck | Why | Fix, in order |
| --- | --- | --- |
| Filtered and sorted search | Without a matching index MySQL scans and sorts many rows | Run `EXPLAIN ANALYZE`, add composite indexes for the common filter and sort pairs |
| `COUNT(*)` on every search | Counts all matches each time | Cache it, cap it ("1000+"), or drop the total |
| `OFFSET` paging | Page 5,000 reads and throws away everything before it | Keyset paging: `WHERE (price, id) > (?, ?)` |
| Full-text search | The ngram index grows large and ranking is basic | A search engine fed from MySQL, accepting a short delay |
| Filter values | `GET /api/listings/filters` scans the table | Cache it, or compute it after each import |
| Map | Returns at most 1000 points, so most offers are missing | Filter by the visible area and cluster on the server |
| Recommendations | Scores every offer in the application | Pre-filter in SQL by district and price, or precompute |

## Scenario: 100 times more visitors

```mermaid
flowchart LR
    U["Visitors"] --> CDN["CDN: static files and photos"]
    CDN --> LB["load balancer"]
    LB --> A1["API"]
    LB --> A2["API"]
    A1 & A2 --> R[("cache: filters, popular searches,<br/>rate limit counters")]
    A1 & A2 -->|"writes"| P[("MySQL primary")]
    A1 & A2 -->|"searches"| RR[("read replicas")]
    P -.->|"replication"| RR
```

1. **Measure** latency and errors per endpoint.
2. **Move photos and static files to a CDN.** It removes most requests with no logic change.
3. **Run several API instances.** Sessions are already in MySQL, so instances share no session state.
4. **Fix what is per instance:** rate limit counters and the recommendation cache.
5. **Add caching** for anonymous searches and filter values.
6. **Add read replicas.** Searches go to replicas, writes to the primary. A new favorite may be missing from a replica for a moment, so reads of your own data stay on the primary.
7. **Watch the connection pool:** instances times pool size must stay under MySQL's connection limit.

Sharding is the last resort. Offers split naturally by city, and the data here is far from needing it.

## Scenario: 50 sources, refreshed every hour

| Bottleneck | Fix |
| --- | --- |
| Offer pages are fetched one after another with a 1.5 s delay | More workers across **different** sources. The delay per portal stays, to avoid being blocked |
| One task imports one whole sample | One task per search page or per offer, so a failure repeats less work |
| No scheduler | A scheduler that publishes tasks, with a lock so a source is not imported twice at once |
| Everything is fetched again | Fetch only new or changed offers, using the portal's modification date |
| Removed offers stay forever | Mark offers not seen for N runs as inactive |
| One adapter per source in code | A common interface, contract tests per adapter, alerts when rejections rise |

Arithmetic worth saying aloud: at 1.5 s per request, one worker reads about 2,400 pages an hour. A source with 20,000 offers cannot be fully re-read every hour by one polite worker.

The queue already helps: workers are consumers, so adding capacity means starting more of them, and the upsert on `(source, external_id)` makes a repeated task harmless.

## Scenario: heavy AI use

| Bottleneck | Fix |
| --- | --- |
| Enrichment cost grows with new offers | Already done: only new or changed text is processed (hash of title and description). Next: a cheaper model, batching |
| Enrichment speed: one task, 4 threads | Split into batches and run more workers, within the provider's limits |
| Chat: 8 concurrent streams per instance | More instances. Conversations and per-user counters are already in MySQL |
| A runaway bill | Already limited: a total budget in LiteLLM, per-user and per-address rate limits |
| Chat history grows | Already limited: 30 conversations per user, 30 days idle. Checkpoints still grow with long conversations |

## What if something fails

| Failure | Today | Better |
| --- | --- | --- |
| A portal is down | Two retries, then dead-letter queue. The other source is unaffected | Alert and automatic retry later |
| A worker dies during an import | The message is delivered again, the run ID and upsert make it safe | Same |
| RabbitMQ is down | No imports. Browsing works | A clustered broker |
| The model is down or the budget is used up | Search works, new descriptions show as plain text, chat reports the problem | A fallback model |
| MySQL is down | The whole product is down | Failover replica, backups |

## One answer to remember

> I would measure first. The data path is the weak point: one MySQL with search, counting, and offset paging. I would add indexes and keyset paging, cache what many visitors share, move photos to a CDN, then run more API instances and read replicas. Importing already scales by adding workers, limited by how politely we may call the portals.
