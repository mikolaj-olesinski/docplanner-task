"""The list of a user's conversations. The messages themselves live in the LangGraph checkpointer (same SQLite file)."""

import sqlite3

MAX_THREADS_PER_USER = 30
TITLE_LENGTH = 60


class ThreadStore:
    """One row per conversation: user, thread id, mode and a title taken from the first question."""

    def __init__(self, path: str = ":memory:"):
        # Statements are tiny and run on the event loop thread; WAL lets the checkpointer write the same file meanwhile.
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS threads (user_id INTEGER NOT NULL, thread_id TEXT NOT NULL, mode TEXT NOT NULL, "
            "title TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (user_id, thread_id))"
        )
        self.db.execute(
            "CREATE INDEX IF NOT EXISTS threads_recent ON threads (user_id, updated_at DESC)"
        )

    def touch(self, user_id: int, thread_id: str, mode: str, first_message: str) -> list[str]:
        """Record that the thread was used. Returns the ids of old threads dropped to stay within the per-user limit."""
        title = " ".join(first_message.split())[:TITLE_LENGTH]
        self.db.execute(
            "INSERT INTO threads (user_id, thread_id, mode, title) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id, thread_id) DO UPDATE SET updated_at = strftime('%Y-%m-%d %H:%M:%f', 'now')",
            (user_id, thread_id, mode, title),
        )
        old = [
            r["thread_id"]
            for r in self.db.execute(
                "SELECT thread_id FROM threads WHERE user_id = ? ORDER BY updated_at DESC, rowid DESC LIMIT -1 OFFSET ?",
                (user_id, MAX_THREADS_PER_USER),
            )
        ]
        for thread in old:
            self.delete(user_id, thread)
        return old

    def list(self, user_id: int, mode: str | None = None) -> list[dict]:
        rows = self.db.execute(
            "SELECT thread_id, mode, title, updated_at FROM threads WHERE user_id = ? AND (? IS NULL OR mode = ?) "
            "ORDER BY updated_at DESC, rowid DESC",
            (user_id, mode, mode),
        )
        return [
            {
                "threadId": r["thread_id"],
                "mode": r["mode"],
                "title": r["title"],
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]

    def get(self, user_id: int, thread_id: str) -> dict | None:
        row = self.db.execute(
            "SELECT thread_id, mode, title FROM threads WHERE user_id = ? AND thread_id = ?",
            (user_id, thread_id),
        ).fetchone()
        return (
            {"threadId": row["thread_id"], "mode": row["mode"], "title": row["title"]}
            if row
            else None
        )

    def delete(self, user_id: int, thread_id: str) -> bool:
        return (
            self.db.execute(
                "DELETE FROM threads WHERE user_id = ? AND thread_id = ?", (user_id, thread_id)
            ).rowcount
            > 0
        )
