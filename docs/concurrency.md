# Concurrency and load: what can go wrong and what the code does about it

This page explains the failure modes that appear when many people use the API at once, and the choices made against them. It is written to be read before a review conversation: each section says what the problem is, why it happens, and how the code handles it.

## What a deadlock is

Two database transactions each hold a lock that the other one needs, so each waits for the other forever. MySQL notices the circle, aborts one transaction (the "victim") with error **1213, "Deadlock found when trying to get lock; try restarting transaction"**, and lets the other continue. The victim is rolled back completely.

A deadlock is not a bug in MySQL and it is not rare under load. It is a property of two requests touching the same rows in different order. Two defences work together:

1. **Take locks in one agreed order**, so a circle cannot form. Requests that need the same rows then queue up in a line.
2. **Retry**, because the victim is rolled back and nothing was saved. Running it again is safe and almost always succeeds.

A related error is **1205, lock wait timeout**: a request waited too long for a lock (default 50 s). It is retried the same way.

## Where deadlocks were possible

### Adding favorites (`FavoriteService.AddAsync`)

Before: one statement, `INSERT IGNORE ... SELECT ... WHERE (SELECT COUNT(*) FROM favorites WHERE user_id = ...) < 500`. In InnoDB's default `REPEATABLE READ` mode an `INSERT ... SELECT` locks the rows it reads (shared next-key locks), then wants to insert into the same index range. Two requests of **the same user** (double click, two tabs, a retrying client) each took the shared lock first and then each needed to insert into the range the other had locked: a deadlock, answered with HTTP 500. `ConcurrencyApiTests` reproduced it on the old code (500 with "Deadlock found") by sending 120 parallel `PUT /api/me/favorites/{id}` for one user.

After: a transaction first locks the user's row (`SELECT id FROM users WHERE id = ? FOR UPDATE`), then counts, then inserts. Requests of one user wait in a line on that single row; nothing locks a range of `favorites` in opposite order. The limit of 500 is now exact too (before, two parallel requests at 499 could both pass).

### Logging in and merging a guest's favorites (`AccountService.LoginAsync`)

Before: the merge (`INSERT IGNORE ... SELECT` from the guest's favorites, then `DELETE` of the guest) ran in the same transaction as a `DELETE` of all expired sessions. Two logins into one account from two devices, or a login while the account added a favorite, could lock the same rows in opposite order.

After: the transaction first locks the user rows involved (account and guest) in **ascending id order** in one statement (`SELECT ... WHERE id IN (...) ORDER BY id FOR UPDATE`). Because the order is the same for everybody, the transactions form a line. Because `AddAsync` locks the same user row, adding a favorite and merging also queue instead of colliding.

### Cleaning up sessions

Before: every register, login and new guest deleted all expired sessions inside its own transaction. That is a range delete on the `sessions_expires` index, which holds gap locks that other transactions of the same kind run into. Now a background service (`SessionCleanup`) does it every ten minutes in batches of 1000, outside any user-facing transaction.

## Retry (`Data/DbRetry.cs`)

Every transactional operation of the API runs through `DbRetry.RunAsync`. On 1213 or 1205 it waits a short random time (10-40 ms times the attempt number, so colliding transactions do not retry in step) and runs the whole operation again, up to 4 attempts. Rules that make this safe:

- The operation opens its own connection and transaction, so a retry starts clean.
- Slow or external work (password hashing) happens **before** the retry loop, so a retry does not repeat it.
- Other database errors are not retried.

The import and enrichment workers already retry the same two errors (`TRANSIENT_DB_ERRORS` in `worker/pipeline.py`).

## Does retry replace a queue?

No, and a queue would not help here. A queue is for work that can wait and be done later by someone else (imports, LLM enrichment). A favorite click needs an immediate answer in the same HTTP request, so the request must do the database work itself. The right tools for that are ordered locks and retry. The API is also **stateless**: it keeps nothing in memory that another request needs (sessions live in MySQL), so any number of API instances can run behind a load balancer. The remaining stateful parts are named in [Scaling](#what-scales-and-what-does-not).

## Limits on attempts and on creating rows

| Limit | Where | Why |
| --- | --- | --- |
| 5 wrong passwords in a row lock the account for 5 minutes (`429`, `Retry-After`) | `users.failed_logins`, `users.locked_until`; checked before the password hash | Stops guessing a password. Stored in MySQL, so every API instance sees it. A correct password resets the count. A locked account costs one cheap query, not a 600,000-round hash. Trade-off: someone can lock a known e-mail on purpose for five minutes. |
| 10 register/login calls per address and minute (`429`) | ASP.NET rate limiter, `RateLimits:AuthPerMinute` | Each call runs a deliberately slow hash, so unlimited calls would use all CPU. Also covers unknown e-mails, which have no account to lock. |
| 30 `POST /api/session` per address and minute (`429`) | `RateLimits:SessionPerMinute` | A request without a valid cookie creates a user and a session. |

The address comes from `X-Forwarded-For`, which nginx sets. The API trusts that header from any sender, which is correct only while the API port is reachable through nginx alone (it is published on `127.0.0.1`). If the API is ever exposed directly, list the proxy in `KnownProxies` in `Program.cs` instead. Counters are kept in each API instance's memory, so with N instances the effective limit is up to N times higher; the account lock is exact because it is in the database.

## Abandoned guests

A guest user is created by the first request without a cookie, so crawlers and bots create them too. `SessionCleanup` removes expired sessions, then guests that have no session left (their cookie expired after 90 days; a registered account is never removed). Guest favorites go with them (`ON DELETE CASCADE`). It runs in every API instance, but a MySQL named lock (`GET_LOCK`) lets only one do the work at a time. Chat conversations of a removed guest stay in the chat service until the chat store cleans them (see [AI chat](chat.md)).

## Recommendations

`GET /api/me/recommendations` scored every offer against every favorite, after reading the whole listings table, on each request. Now:

- The facts of all offers are cached in memory for 60 seconds and shared by all users (`Recommendations:TraitsCacheSeconds`, `0` turns the cache off). Offers change only when an import runs.
- Only the 20 newest favorites are used for scoring, so the work per request is bounded by (offers x 20). Every favorite, also an older one, is still left out of the results.
- Still open: with hundreds of thousands of offers the scan itself must move to SQL (pre-filter by district and price range) or to vector search.

## What scales and what does not

| Part | State | Notes |
| --- | --- | --- |
| API (.NET) | Stateless | Any number of instances. Rate limit counters and the traits cache are per instance. Limited by MySQL connections (pool of 100 per instance by default). |
| nginx | Stateless | Resolves the API address once at start. |
| MySQL | Stateful, one instance | Replication and backups are not set up. |
| Import workers | One per source on purpose | Politeness toward the portals, not a technical limit. |
| Enrichment worker | One | Two would pick the same offers and pay the LLM twice. |
| Chat service | Stateless since conversations, checkpoints and rate limit counters are in MySQL | Any number of instances. The cap on streams at once (`CHAT_MAX_CONCURRENT_TURNS`) is per instance. Not yet run with two instances. |
| Photos | Local Docker volume | One host; object storage plus a CDN is the next step. |

## Tests

`ConcurrencyApiTests` sends bursts of parallel requests (favorites of one user, add and remove, twelve logins into one account) and expects every response to be a success. `ThrottlingApiTests` covers the account lock, the per-address limits (including `X-Forwarded-For`), the cleanup and the cache. `DbRetryTests` covers the retry rules. Deadlocks depend on timing, so a passing run is evidence, not proof; the burst sizes were chosen so that the old code failed on most runs.
