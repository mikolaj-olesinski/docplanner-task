# Database

All listing data lives in one MySQL 8.4 database called `listings`. This guide explains the tables, the indexes, how each part of the system writes and reads, and where the design stops scaling. For the queues that feed it see [Infrastructure](infrastructure.md). For deadlocks and retries see [Concurrency](concurrency.md).

## At a glance

- **One database, one MySQL instance**, in Compose service `mysql` with the volume `mysql-data`. There is no replica and no backup job.
- **Schema files** in `infra/mysql/` run in name order, **only when the volume is created**. There is no migration tool (see [Creating and changing the schema](#creating-and-changing-the-schema)).
- **Character set** `utf8mb4` with collation `utf8mb4_0900_ai_ci`: accent- and case-insensitive, so a search for `krakow` matches `Kraków`.
- **Missing value is `NULL`** in every optional column. The API returns `null` and filters leave out offers whose value is unknown.
- **Full-text search** uses the `ngram` parser because Polish has no stemmer here. The server starts with `--innodb-ft-enable-stopword=OFF`, otherwise two-letter tokens with `a` or `i` would be dropped from the index.
- **Timestamps are UTC.** Workers connect with `time_zone="+00:00"`, and `DATETIME` columns hold UTC without a zone.

### Who connects

```mermaid
flowchart LR
    W["import workers<br/>worker-otodom, worker-olx"] -->|"write listings, photos, runs"| L[("database listings")]
    E["worker-enrich"] -->|"write enrichment"| L
    A["ASP.NET Core API"] -->|"read offers<br/>write accounts, favorites, own offers"| L
    G["Grafana"] -->|"SELECT on 5 tables"| L
    C["chat service"] -->|"own tables"| H[("database chat")]
    M["chat MCP tools"] -->|"HTTP"| A
```

| MySQL user | Used by | Rights |
| --- | --- | --- |
| `listings_worker` | Import workers, enrichment worker, and the API | All privileges on `listings` (created from `MYSQL_USER`) |
| `grafana_reader` | Grafana | `SELECT` on `import_runs`, `listings`, `listing_photos`, `listing_enrichment`, `enrichment_runs` |
| `chat` | Chat service | All privileges on the separate database `chat`, nothing on `listings` |
| `root` | Init scripts and manual migrations | Everything |

The API and the workers share one account today. Splitting it (a read-only account for the read paths of the API) is listed under [Limits](#limits-and-what-i-would-change).

## Tables

```mermaid
erDiagram
    import_runs ||--o{ listings : "last_run_id, no foreign key"
    listings ||--o{ listing_photos : "up to 10"
    listings ||--o| listing_enrichment : "one row, from the LLM"
    listings ||--o| listing_authors : "user-published offers only"
    users ||--o{ listing_authors : publishes
    users ||--o{ sessions : "browser sessions"
    users ||--o{ favorites : saves
    listings ||--o{ favorites : "saved in"
    enrichment_runs {
        char id PK
        int selected
        int succeeded
        int failed
    }
    import_runs {
        char id PK
        varchar source
        enum status
        int fetched
        int saved
        int rejected
    }
    listings {
        bigint id PK
        varchar source UK
        varchar external_id UK
        varchar title
        decimal price_pln
        decimal area_m2
        varchar city
        json source_fields
        char last_run_id
    }
    listing_photos {
        bigint listing_id PK
        tinyint position PK
        varchar source_url
        varchar local_path
    }
    listing_enrichment {
        bigint listing_id PK
        char source_hash
        enum status
        mediumtext description_md
        boolean balcony
        json highlights
    }
    listing_authors {
        bigint listing_id PK
        bigint user_id
        varchar display_name
    }
    users {
        bigint id PK
        varchar email UK
        varchar password_hash
    }
    sessions {
        char token_hash PK
        bigint user_id
        timestamp expires_at
    }
    favorites {
        bigint user_id PK
        bigint listing_id PK
    }
```

`import_runs.id` and `enrichment_runs.id` are Celery task IDs. `listings.last_run_id` stores the ID of the import that last touched the offer, but it is **not** a foreign key: a run row is written in the same transaction as the offers, and a run that failed has no offers.

### Listings

`listings` holds one row per offer, imported or published by a user.

| Group | Columns | Notes |
| --- | --- | --- |
| Identity | `source`, `external_id` | `source` is `otodom`, `olx`, or `manual` (`external_id` is then a generated UUID). The pair is unique: the same offer imported again updates its row |
| Text | `title`, `description`, `url` | `url` is `NULL` for user-published offers |
| Place | `city`, `district`, `latitude`, `longitude` | `DECIMAL(9,6)`, so no floating point rounding in coordinates |
| Numbers | `price_pln`, `price_per_m2_pln`, `area_m2`, `rooms`, `floor` | `DECIMAL` for money and area, `TINYINT UNSIGNED` for counts. `floor` 0 means ground floor |
| Classes | `market` (`primary`, `secondary`), `advertiser_type` (`private`, `business`) | `ENUM` so a wrong value is rejected by MySQL |
| Cross links | `cross_listing_ref` | Otodom offers copied from OLX, e.g. `olx:1115289984` |
| Audit | `source_fields` (JSON), `last_run_id`, `first_seen_at`, `updated_at` | `source_fields` keeps selected raw portal fields so a parser fix can re-read old offers |

Contact details and seller names are never stored.

IDs from the portals use `CHARACTER SET ascii COLLATE ascii_bin` (case-sensitive, one byte per character), which makes their indexes small and comparisons exact. `first_seen_at` is set once. `updated_at` changes on every import because `last_run_id` changes with it.

### Photos

`listing_photos` has the primary key `(listing_id, position)`: up to 10 rows per offer in the portal's order, position 0 is the main photo. `source_url` is the CDN address and `local_path` is the file in the photo volume, `NULL` if the download failed or the import ran offline. A foreign key with `ON DELETE CASCADE` removes the rows with their offer.

### Enrichment

`listing_enrichment` has one row per offer (the primary key is `listing_id`): `source_hash` (SHA-256 of the title and description that were sent), `status`, the model name, `description_md`, the facts (`balcony`, `parking`, `elevator`, `monthly_fee_pln`, `property_condition`), `highlights` (JSON), the error, and token counts. A fact is `NULL` when the description does not say: "not mentioned" is not "no". `enrichment_runs` holds one row per task for the dashboards.

### Runs

`import_runs` has one row per import task: source, status (`succeeded` or `failed`), attempts, counts (fetched, saved, rejected, photos), error, worker, and times. It is the log that Grafana reads, and its primary key is what makes a repeated delivery of the same task harmless.

### Accounts

| Table | Content |
| --- | --- |
| `users` | Every visitor starts as a guest without an e-mail. Registering fills `email` and `password_hash` (PBKDF2-SHA256) on the same row, so what the guest saved stays. `failed_logins` and `locked_until` implement the log-in lock |
| `sessions` | `token_hash` is the SHA-256 of the cookie token, so a leaked database cannot be replayed. Rows have `expires_at` |
| `favorites` | `(user_id, listing_id)`, at most 500 per user (enforced in the API) |
| `listing_authors` | Links a user-published offer to its author and a display name. `ON DELETE RESTRICT` on the user keeps an author from being deleted by accident |

### Chat database

The chat service keeps its state in a separate database `chat`, with its own user, so the listings data and the chat state have separate credentials. The service creates its tables itself: conversations (`chat_threads`), per-minute rate limit counters (`chat_hits`), and LangGraph checkpoints. Keeping it in MySQL, not in memory, lets several chat instances share it.

## Indexes

| Table | Index | Serves |
| --- | --- | --- |
| `listings` | `PRIMARY KEY (id)` | Detail page, joins from photos, enrichment, and favorites |
| `listings` | `UNIQUE (source, external_id)` | The upsert of imports: a repeated offer updates its row |
| `listings` | `(city, area_m2)` | City equality with an area range, e.g. Kraków 40 to 80 m² |
| `listings` | `(city, price_pln)` | City equality with a price range or a price sort |
| `listings` | `(cross_listing_ref)` | Finding the offers that were copied from another portal |
| `listings` | `FULLTEXT (title, description)` with `ngram` | The search box (`MATCH ... AGAINST`) |
| `listing_photos` | `PRIMARY KEY (listing_id, position)` | The main photo of many offers (`position = 0`) and all photos of one offer in order |
| `listing_enrichment` | `PRIMARY KEY (listing_id)` | The `LEFT JOIN` from `listings` |
| `listing_enrichment` | `(balcony)`, `(parking)`, `(elevator)` | The amenity filters |
| `import_runs`, `enrichment_runs` | `(finished_at)` | Recent runs in dashboards |
| `users` | `UNIQUE (email)` | Log-in lookup and "e-mail already used" |
| `sessions` | `PRIMARY KEY (token_hash)`, `(user_id)`, `(expires_at)` | Cookie lookup, a user's sessions, and the cleanup of expired ones |
| `favorites` | `PRIMARY KEY (user_id, listing_id)` | A user's list and the "already saved" check |
| `listing_authors` | `(user_id, listing_id)` | "My offers" |

The order of columns in a composite index matters. `(city, price_pln)` serves `city = ? AND price_pln BETWEEN ...` and `city = ? ORDER BY price_pln`, but not a query on `price_pln` alone.

### Searches that no index serves

These are fine at the current 100 offers and are the first things to look at at scale:

- `district`, `rooms`, `market`, and `price_per_m2_pln` filters have no index of their own.
- The default sort (`published_at DESC`) and the sorts by area descending and price per m² have no matching index, so MySQL sorts the matching rows.
- `ORDER BY ... LIMIT ... OFFSET ...` reads and throws away `offset` rows, so deep pages get slower.
- Each search runs a separate `COUNT(*)` with the same filters.

The index choices come from the shape of the queries. They were not checked with `EXPLAIN` for this guide: run it (see [Look inside](#look-inside)) before relying on them at a larger size.

## How writes work

```mermaid
flowchart TD
    subgraph Import["Import task, one transaction"]
        I1["INSERT import_runs<br/>key = task ID"] --> I2{"duplicate key?"}
        I2 -->|"yes"| I3["return the stored status<br/>write nothing else"]
        I2 -->|"no"| I4["UPSERT listings<br/>ON DUPLICATE KEY UPDATE"]
        I4 --> I5["DELETE then INSERT listing_photos"]
        I5 --> I6["COMMIT"]
    end
    subgraph Enrich["Enrichment task"]
        E1["read pending offers<br/>no transaction held during LLM calls"] --> E2["UPSERT listing_enrichment<br/>one row per offer"]
        E2 --> E3["INSERT enrichment_runs, COMMIT"]
    end
    subgraph Api["API write"]
        A1["lock the user row<br/>SELECT ... FOR UPDATE"] --> A2["count, INSERT IGNORE favorite"] --> A3["COMMIT, retry on deadlock"]
    end
```

### Imports

- **One transaction per task.** The run row, the upserted offers, and the replaced photo rows are committed together or not at all.
- **Upsert.** `INSERT ... ON DUPLICATE KEY UPDATE` on `(source, external_id)` updates all columns of an existing offer and keeps `first_seen_at`. A repeated import never creates a duplicate. Because an upsert that hits an existing row can still use up an auto-increment value, gaps in `listings.id` are normal.
- **Idempotent by run ID.** The task ID is the primary key of `import_runs`. If it already exists, the same task was delivered twice and the second delivery changes nothing.
- **Photos are replaced.** The rows of each affected offer are deleted and inserted again so that the table always matches the last import.
- **Short transactions.** Downloading photos and reading the portals happen before the transaction starts, so locks are held only for the writes.
- **Retries.** Lost connection, deadlock, and lock wait timeout (`TRANSIENT_DB_ERRORS` in `worker/pipeline.py`) are retried by the task, twice, after 2 and 4 seconds.

### Enrichment

The worker reads the pending offers in a short transaction and then calls the model with no database connection held. The results are upserted in one transaction, one row per offer, together with one `enrichment_runs` row. An offer is selected again only when its `source_hash` changed or its last status was `failed`. Offers skipped because the model budget ran out are not written, so the next run takes them.

### The API

- **User-published offers** are inserted into `listings` with `source = 'manual'` and a row in `listing_authors`.
- **Favorites.** A transaction locks the user's row (`SELECT ... FOR UPDATE`), counts the favorites, and inserts with `INSERT IGNORE`. Requests of one user queue on that one row, and the limit of 500 is exact. Without the lock, `INSERT ... SELECT` in `REPEATABLE READ` deadlocked under parallel clicks.
- **Log-in.** The log-in transaction locks the involved user rows in ascending ID order, so two log-ins form a line instead of a deadlock cycle.
- **Retry.** Every transactional API operation runs through `DbRetry`: on error 1213 (deadlock) or 1205 (lock wait timeout) it waits a short random time and runs the whole operation again, up to four attempts.
- **Cleanup.** A background service deletes expired sessions and abandoned guests in batches of 1000 every ten minutes. A MySQL named lock (`GET_LOCK`) lets only one API instance do it at a time.

The default isolation level is InnoDB's `REPEATABLE READ`. Details of the failure modes are in [Concurrency](concurrency.md).

## How reads work

```mermaid
flowchart LR
    Q["GET /api/listings?..."] --> B["BuildWhere<br/>filters become SQL conditions"]
    B --> C["SELECT COUNT(*)"]
    B --> P["SELECT page of offers<br/>ORDER BY, LIMIT, OFFSET"]
    P --> F["SELECT main photo rows<br/>WHERE position = 0 AND listing_id IN ..."]
    C & P & F --> R["JSON page"]
```

- **One query builder.** The list and the map use the same `WHERE` clause, so they always show the same offers.
- **Parameterized SQL.** Values go in as parameters, never as text in the SQL.
- **Enrichment join.** The query uses `LEFT JOIN listing_enrichment e ON e.listing_id = l.id AND e.status = 'succeeded'`, so an offer without enrichment still appears. An amenity filter such as `e.balcony = TRUE` leaves out offers whose value is `NULL`.
- **Search.** The text box becomes `MATCH(title, description) AGAINST (... IN BOOLEAN MODE)` with every word as a required phrase (`+"word"`). With ngram, "krak" finds "Kraków" but not "krakers". Relevance sorting uses the same `MATCH`.
- **Stable paging.** `l.id DESC` is always the last sort key, so pages never overlap or skip offers that tie on price.
- **Sorting `NULL`.** Sorts put offers with an unknown value last (`price_pln IS NULL, price_pln`).
- **Photos in one extra query**, not one per offer.
- **Map.** At most 1000 points with coordinates.
- **Never calls a model.** Facts and Markdown come from `listing_enrichment`.

## Creating and changing the schema

`docker-entrypoint-initdb.d` runs the files in `infra/mysql/` in name order, once, when `mysql-data` is empty:

| File | Content |
| --- | --- |
| `01-schema.sql` | Database collation, `import_runs`, `listings`, `listing_photos`, `listing_enrichment`, `enrichment_runs`, `users`, `sessions`, `favorites` |
| `02-grafana-reader.sh` | The read-only user for Grafana |
| `03-manual-listings.sql` | Makes `url` and `last_run_id` nullable, adds `listing_authors` |
| `04-login-throttle.sql` | Adds `failed_logins` and `locked_until` to `users` |
| `05-chat-database.sh` | The `chat` database and its user |

There is no migration tool. An existing volume needs each new file applied by hand (the commands are in [Infrastructure](infrastructure.md#upgrade-an-existing-database-for-user-published-offers)), and `docker compose down --volumes` starts from an empty database. Running a file twice is not always safe: `ALTER TABLE ... ADD COLUMN` in `04-login-throttle.sql` fails the second time.

If the volume was created before the stopword setting, rebuild the full-text index once:

```sql
ALTER TABLE listings DROP INDEX listings_text,
  ADD FULLTEXT KEY listings_text (title, description) WITH PARSER ngram;
```

## Look inside

```sh
docker compose exec mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --user=root listings'
```

```sql
SHOW TABLES;
SHOW INDEX FROM listings;
SELECT source, COUNT(*) FROM listings GROUP BY source;
SELECT id, source, status, fetched, saved, rejected FROM import_runs ORDER BY finished_at DESC LIMIT 5;
EXPLAIN SELECT id FROM listings WHERE city = 'Kraków' AND price_pln BETWEEN 500000 AND 800000;
EXPLAIN SELECT id FROM listings ORDER BY published_at DESC LIMIT 20;
```

The first `EXPLAIN` should name `listings_city_price` in the `key` column. For the second, look for `Using filesort`, which confirms the missing index described above. The Grafana dashboard "Listings data" shows row counts, missing values by source, and table and index sizes.

## Limits and what I would change

| Limit | Why it matters | Next step |
| --- | --- | --- |
| One MySQL instance, no replica or backup | A lost volume is lost data | Backups first, then a replica for reads |
| One MySQL user for workers and API | The API can write tables it only reads | A read-only account for the API read paths |
| No migration tool, manual `ALTER` scripts | Easy to apply a change to one environment and forget another | A migration runner (for example a versioned tool run at start) |
| Offset paging and a `COUNT(*)` per search | Cost grows with page depth and table size | Keyset paging on `(sort key, id)` and an approximate or cached count |
| Few secondary indexes | District, rooms, and the default sort are unindexed | Check with `EXPLAIN`, then add `(city, district, price_pln)` or a `published_at` index where it pays off |
| Full-text search in MySQL with ngram | Recall is good, ranking is basic | OpenSearch when ranking or volume needs it |
| Photos on a local volume | Workers and API must share a host | Object storage plus a CDN |
| `listing_photos` delete and insert on every import | Needless writes when photos did not change | Compare and write only the differences |
| Fixtures and real data share the database | Tests and demo offers mix | Separate Compose projects, as the integration tests already advise |
