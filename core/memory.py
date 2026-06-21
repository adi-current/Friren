"""
core/memory.py — Persistent memory for Friren.

Two stores live in a single SQLite database (friren.db):

  1. conversation_history
     Rolling buffer of the last N (user, assistant) turns.
     Used to give the LLM context across a session.
     Older rows are pruned automatically when inserting.

  2. key_value_store
     Arbitrary key→value pairs for preferences, facts, etc.
     Values are stored as JSON-encoded strings.

The database is created automatically on first run.
All operations are synchronous — this module is only called from
the voice worker thread, never from the GUI thread.

Usage
-----
    from core.memory import Memory
    mem = Memory("friren.db")

    # Conversation history
    mem.add_turn("user",      "What time is it?")
    mem.add_turn("assistant", "It's 3:42 PM.")
    history = mem.get_history()   # list of {"role": ..., "content": ...}

    # Key-value store
    mem.set("user_name", "Adi")
    name = mem.get("user_name")   # "Adi"
"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from core.logger import get_logger

log = get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation_history (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    role      TEXT    NOT NULL,          -- "user" or "assistant"
    content   TEXT    NOT NULL,
    timestamp REAL    NOT NULL
);

CREATE TABLE IF NOT EXISTS key_value_store (
    key       TEXT PRIMARY KEY,
    value     TEXT NOT NULL,             -- JSON-encoded
    updated   REAL NOT NULL
);
"""


class Memory:
    """
    Thread-safe (single-thread use) SQLite-backed memory store.

    Parameters
    ----------
    db_path : str
        Path to the SQLite database file.  Created if it doesn't exist.
    max_history_turns : int
        Maximum number of (user, assistant) turn *pairs* to keep.
        Older turns are pruned on insert.  Default: 6 pairs = 12 rows.
    """

    def __init__(self, db_path: str = "friren.db", max_history_turns: int = 6) -> None:
        self._db_path = db_path
        self._max_rows = max_history_turns * 2   # pairs → individual messages
        self._conn = self._connect()
        log.info("Memory store opened: %s (max %d turns)", db_path, max_history_turns)

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA)
        conn.commit()
        return conn

    # ------------------------------------------------------------------
    # Conversation history
    # ------------------------------------------------------------------

    def add_turn(self, role: str, content: str) -> None:
        """
        Append a single message and prune old messages so the table
        never exceeds max_history_turns * 2 rows.
        """
        if role not in ("user", "assistant", "system"):
            raise ValueError(f"Invalid role: {role!r}")

        with self._conn:
            self._conn.execute(
                "INSERT INTO conversation_history (role, content, timestamp) "
                "VALUES (?, ?, ?)",
                (role, content, time.time()),
            )
            # Prune: keep only the most recent N rows
            self._conn.execute(
                """
                DELETE FROM conversation_history
                WHERE id NOT IN (
                    SELECT id FROM conversation_history
                    ORDER BY id DESC
                    LIMIT ?
                )
                """,
                (self._max_rows,),
            )

    def get_history(self) -> list[dict[str, str]]:
        """
        Return conversation history as a list of role/content dicts,
        oldest first — ready to pass directly to ollama.chat(messages=...).
        """
        rows = self._conn.execute(
            "SELECT role, content FROM conversation_history ORDER BY id ASC"
        ).fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in rows]

    def clear_history(self) -> None:
        """Wipe conversation history (e.g. after a long idle period)."""
        with self._conn:
            self._conn.execute("DELETE FROM conversation_history")
        log.info("Conversation history cleared")

    def history_turn_count(self) -> int:
        """Number of individual messages currently stored."""
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM conversation_history"
        ).fetchone()
        return row["n"] if row else 0

    # ------------------------------------------------------------------
    # Key-value store
    # ------------------------------------------------------------------

    def set(self, key: str, value: Any) -> None:
        """Persist an arbitrary JSON-serialisable value."""
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO key_value_store (key, value, updated) "
                "VALUES (?, ?, ?)",
                (key, json.dumps(value), time.time()),
            )

    def get(self, key: str, default: Any = None) -> Any:
        """Retrieve a value; returns default if the key doesn't exist."""
        row = self._conn.execute(
            "SELECT value FROM key_value_store WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def delete(self, key: str) -> None:
        with self._conn:
            self._conn.execute(
                "DELETE FROM key_value_store WHERE key = ?", (key,)
            )

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
