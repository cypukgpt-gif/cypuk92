from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import aiosqlite

from .models import StoredMessage


SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    author_id TEXT,
    author_name TEXT,
    author_username TEXT,
    chat_title TEXT,
    text TEXT,
    reply_to_message_id TEXT,
    forward_from TEXT,
    media_type TEXT,
    media_paths TEXT NOT NULL DEFAULT '[]',
    raw_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(platform, chat_id, message_id, event_type, sent_at)
);

CREATE INDEX IF NOT EXISTS idx_messages_chat_time
    ON messages(platform, chat_id, sent_at);

CREATE INDEX IF NOT EXISTS idx_messages_platform_time
    ON messages(platform, sent_at);

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class ArchiveStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._db: Optional[aiosqlite.Connection] = None

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("ArchiveStore is not connected")
        return self._db

    async def save_message(self, message: StoredMessage) -> bool:
        row = message.to_row()
        try:
            await self.db.execute(
                """
                INSERT INTO messages (
                    platform, chat_id, message_id, event_type,
                    sent_at, received_at, author_id, author_name, author_username,
                    chat_title, text, reply_to_message_id, forward_from,
                    media_type, media_paths, raw_json
                ) VALUES (
                    :platform, :chat_id, :message_id, :event_type,
                    :sent_at, :received_at, :author_id, :author_name, :author_username,
                    :chat_title, :text, :reply_to_message_id, :forward_from,
                    :media_type, :media_paths, :raw_json
                )
                """,
                row,
            )
            await self.db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False

    async def get_state(self, key: str) -> Optional[str]:
        cursor = await self.db.execute(
            "SELECT value FROM sync_state WHERE key = ?",
            (key,),
        )
        row = await cursor.fetchone()
        return None if row is None else row["value"]

    async def set_state(self, key: str, value: str) -> None:
        await self.db.execute(
            """
            INSERT INTO sync_state(key, value) VALUES(?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        await self.db.commit()

    async def iter_messages(
        self,
        platform: Optional[str] = None,
        chat_id: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if platform:
            clauses.append("platform = ?")
            params.append(platform)
        if chat_id:
            clauses.append("chat_id = ?")
            params.append(chat_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM messages
            {where}
            ORDER BY sent_at ASC, id ASC
        """
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        cursor = await self.db.execute(sql, params)
        rows = await cursor.fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["media_paths"] = json.loads(item.get("media_paths") or "[]")
            item["raw_json"] = json.loads(item.get("raw_json") or "{}")
            result.append(item)
        return result

    async def stats(self) -> dict[str, Any]:
        cursor = await self.db.execute(
            """
            SELECT platform, COUNT(*) AS cnt
            FROM messages
            GROUP BY platform
            """
        )
        by_platform = {row["platform"]: row["cnt"] for row in await cursor.fetchall()}
        cursor = await self.db.execute("SELECT COUNT(*) AS cnt FROM messages")
        total = (await cursor.fetchone())["cnt"]
        cursor = await self.db.execute(
            """
            SELECT platform, chat_id, chat_title, COUNT(*) AS cnt
            FROM messages
            GROUP BY platform, chat_id
            ORDER BY cnt DESC
            """
        )
        chats = [dict(row) for row in await cursor.fetchall()]
        return {"total": total, "by_platform": by_platform, "chats": chats}
