"""What the chat service keeps besides the LangGraph checkpoints, in the database every chat instance shares.

Two small tables: the list of a user's conversations, and a counter of messages per user and minute for the rate limit.
Nothing is held in the process, so any number of chat instances can run behind the load balancer. `MemoryThreadStore`
has the same methods for tests and for running without a database.
"""

from __future__ import annotations

import time
from datetime import datetime

MAX_THREADS_PER_USER = 30
TITLE_LENGTH = 60
EXPIRE_BATCH = 500

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS chat_threads (
        user_id BIGINT UNSIGNED NOT NULL,
        thread_id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
        mode VARCHAR(16) CHARACTER SET ascii NOT NULL,
        title VARCHAR(255) NOT NULL,
        created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
        updated_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
        PRIMARY KEY (user_id, thread_id),
        KEY chat_threads_recent (user_id, updated_at),
        KEY chat_threads_updated (updated_at)
    )
    """,
    # Fixed one-minute windows: the row for (user, minute) counts the messages that user sent in that minute.
    """
    CREATE TABLE IF NOT EXISTS chat_hits (
        user_id BIGINT UNSIGNED NOT NULL,
        minute_start INT UNSIGNED NOT NULL,
        hits INT UNSIGNED NOT NULL,
        PRIMARY KEY (user_id, minute_start),
        KEY chat_hits_minute (minute_start)
    )
    """,
)


def title_of(first_message: str) -> str:
    return " ".join(first_message.split())[:TITLE_LENGTH]


def stamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


class ThreadStore:
    """MySQL implementation. `pool` is an aiomysql pool whose connections run in autocommit mode and in UTC."""

    def __init__(self, pool):
        self.pool = pool

    async def _run(self, sql, args=(), *, fetch=False):
        async with self.pool.acquire() as connection, connection.cursor() as cursor:
            await cursor.execute(sql, args)
            return await cursor.fetchall() if fetch else cursor.rowcount

    async def setup(self) -> None:
        for statement in SCHEMA:
            await self._run(statement)

    async def touch(self, user_id: int, thread_id: str, mode: str, first_message: str) -> list[str]:
        """Record that the thread was used. Returns the ids of old threads dropped to stay within the per-user limit."""
        await self._run(
            "INSERT INTO chat_threads (user_id, thread_id, mode, title) VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE updated_at = CURRENT_TIMESTAMP(3)",
            (user_id, thread_id, mode, title_of(first_message)),
        )
        rows = await self._run(
            "SELECT thread_id FROM chat_threads WHERE user_id = %s "
            "ORDER BY updated_at DESC, thread_id DESC LIMIT 1000 OFFSET %s",
            (user_id, MAX_THREADS_PER_USER),
            fetch=True,
        )
        old = [row[0] for row in rows]
        for thread in old:
            await self.delete(user_id, thread)
        return old

    async def list(self, user_id: int, mode: str | None = None) -> list[dict]:
        rows = await self._run(
            "SELECT thread_id, mode, title, updated_at FROM chat_threads "
            "WHERE user_id = %s AND (%s IS NULL OR mode = %s) ORDER BY updated_at DESC, thread_id DESC",
            (user_id, mode, mode),
            fetch=True,
        )
        return [
            {"threadId": r[0], "mode": r[1], "title": r[2], "updatedAt": stamp(r[3])} for r in rows
        ]

    async def get(self, user_id: int, thread_id: str) -> dict | None:
        rows = await self._run(
            "SELECT thread_id, mode, title FROM chat_threads WHERE user_id = %s AND thread_id = %s",
            (user_id, thread_id),
            fetch=True,
        )
        return {"threadId": rows[0][0], "mode": rows[0][1], "title": rows[0][2]} if rows else None

    async def delete(self, user_id: int, thread_id: str) -> bool:
        return (
            await self._run(
                "DELETE FROM chat_threads WHERE user_id = %s AND thread_id = %s",
                (user_id, thread_id),
            )
            > 0
        )

    async def hit(self, user_id: int, limit: int) -> bool:
        """Count one message of the user in the current minute. False when that is more than `limit`."""
        minute = int(time.time() // 60)
        async with self.pool.acquire() as connection, connection.cursor() as cursor:
            await cursor.execute(
                "INSERT INTO chat_hits (user_id, minute_start, hits) VALUES (%s, %s, 1) "
                "ON DUPLICATE KEY UPDATE hits = hits + 1",
                (user_id, minute),
            )
            await cursor.execute(
                "SELECT hits FROM chat_hits WHERE user_id = %s AND minute_start = %s",
                (user_id, minute),
            )
            return (await cursor.fetchone())[0] <= limit

    async def expire(self, days: int) -> list[tuple[int, str]]:
        """Remove conversations idle for `days` days and old counters. Returns the removed (user, thread) pairs."""
        await self._run(
            "DELETE FROM chat_hits WHERE minute_start < %s", (int(time.time() // 60) - 5,)
        )
        rows = await self._run(
            "SELECT user_id, thread_id FROM chat_threads "
            "WHERE updated_at < CURRENT_TIMESTAMP(3) - INTERVAL %s DAY LIMIT %s",
            (days, EXPIRE_BATCH),
            fetch=True,
        )
        gone = [(int(user_id), thread_id) for user_id, thread_id in rows]
        for user_id, thread_id in gone:
            await self.delete(user_id, thread_id)
        return gone


class MemoryThreadStore:
    """The same methods without a database, for tests and for running the service on its own."""

    def __init__(self):
        self.threads: dict[tuple[int, str], dict] = {}
        self.counters: dict[tuple[int, int], int] = {}
        self.clock = 0  # orders updates the way the database timestamps do

    async def setup(self) -> None:
        pass

    def _now(self) -> datetime:
        self.clock += 1
        return datetime.fromtimestamp(self.clock)

    async def touch(self, user_id: int, thread_id: str, mode: str, first_message: str) -> list[str]:
        key = (user_id, thread_id)
        if key in self.threads:
            self.threads[key]["updated"] = self._now()
        else:
            self.threads[key] = {
                "mode": mode,
                "title": title_of(first_message),
                "updated": self._now(),
            }
        mine = sorted(
            (k for k in self.threads if k[0] == user_id),
            key=lambda k: (self.threads[k]["updated"], k[1]),
            reverse=True,
        )
        old = [k[1] for k in mine[MAX_THREADS_PER_USER:]]
        for thread in old:
            await self.delete(user_id, thread)
        return old

    async def list(self, user_id: int, mode: str | None = None) -> list[dict]:
        mine = [
            (k, v) for k, v in self.threads.items() if k[0] == user_id and mode in (None, v["mode"])
        ]
        mine.sort(key=lambda item: (item[1]["updated"], item[0][1]), reverse=True)
        return [
            {
                "threadId": k[1],
                "mode": v["mode"],
                "title": v["title"],
                "updatedAt": stamp(v["updated"]),
            }
            for k, v in mine
        ]

    async def get(self, user_id: int, thread_id: str) -> dict | None:
        found = self.threads.get((user_id, thread_id))
        if found is None:
            return None
        return {"threadId": thread_id, "mode": found["mode"], "title": found["title"]}

    async def delete(self, user_id: int, thread_id: str) -> bool:
        return self.threads.pop((user_id, thread_id), None) is not None

    async def hit(self, user_id: int, limit: int) -> bool:
        key = (user_id, int(time.time() // 60))
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key] <= limit

    async def expire(self, days: int) -> list[tuple[int, str]]:
        self.counters = {k: v for k, v in self.counters.items() if k[1] >= time.time() // 60 - 5}
        return []
